"""在临时目录重制并校验六城地铁瓦片，显式发布时才替换城市资产。"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

from nanjing_metro_single_line import ROOT, WORKSPACE, line_parts, read_tracks, route_candidates
from pmtiles.reader import MmapSource, Reader, all_tiles
import mapbox_vector_tile
from shapely import line_merge, union_all
from shapely.geometry import MultiLineString, mapping, shape

sys.path.insert(0, str(ROOT / '处理脚本'))
from build_tiles import schema
from common import city_dir, load_cities

CODES = ('320500', '320200', '320300', '320400', '320600', '321100')
OUTPUT = WORKSPACE / 'backed/target/metro-alignment'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, data, compact=False):
    options = {'separators': (',', ':')} if compact else {'indent': 2}
    path.write_text(json.dumps(data, ensure_ascii=False, **options) + '\n', encoding='utf-8')


def fingerprint(path):
    with path.open('rb') as file:
        return {'bytes': path.stat().st_size, 'sha256': hashlib.file_digest(file, 'sha256').hexdigest()}


def compatible_direction(sequence, selected):
    positions = {station: index for index, station in enumerate(sequence)}
    for previous, _ in selected:
        common = [positions[station] for station in previous['station_ids'] if station in positions]
        if common != sorted(common):
            return False
    return True


def select_routes(candidates, tracks, preferred):
    # 先覆盖最多站点；支线和接续段按未覆盖的站点补入，共用区段沿同一方向。
    remaining = set().union(*(set(service['station_ids']) for service, _ in candidates))
    selected, selected_ways = [], set()
    while remaining or not selected:
        eligible = [(service, ways) for service, ways in candidates
                    if compatible_direction(service['station_ids'], selected)
                    and (not selected or remaining.intersection(service['station_ids']))]
        if not eligible:
            raise ValueError('同方向关系无法覆盖全部市内站点')
        service, ways = min(eligible, key=lambda item: (
            -len(remaining.intersection(item[0]['station_ids'])), item[0]['route_id'] != preferred,
            sum(way not in tracks for way in item[1]), -len(selected_ways.intersection(item[1])),
            item[0]['route_id']))
        if any(len(set(previous['station_ids']).intersection(service['station_ids'])) > 1
               and not set(previous_ways).intersection(ways) for previous, previous_ways in selected):
            raise ValueError('方向关系的共用站间没有共用轨道')
        selected.append((service, ways))
        remaining.difference_update(service['station_ids'])
        selected_ways.update(ways)
    return selected, selected_ways


def align_lines(lines, candidates, tracks, boundary, preferred):
    replacements, report = {}, []
    for feature in lines['features']:
        props = feature['properties']
        line_id = props['line_id']
        selected, ways = select_routes(candidates[line_id], tracks, preferred.get(line_id))
        routes = [service['route_id'] for service, _ in selected]
        missing = sorted(ways.difference(tracks))
        if missing and props.get('track_completeness') != 'source_partial':
            raise ValueError(f"{props['name']} 缺少原本完整的轨道成员：{missing}")
        old = shape(feature['geometry'])
        merged = line_merge(union_all([tracks[way] for way in sorted(ways) if way in tracks]))
        parts = line_parts(merged.intersection(boundary))
        if not parts:
            raise ValueError(f"{props['name']} 裁剪后没有轨道")
        geometry = parts[0] if len(parts) == 1 else MultiLineString(parts)
        if not old.buffer(1e-8).covers(geometry):
            raise ValueError(f"{props['name']} 选中的轨道超出原有线路几何")
        replacements[line_id] = dict(feature, geometry=mapping(geometry), properties=dict(
            props, display_geometry='single_direction', display_route_ids=routes))
        report.append({'line': props['name'], 'ref': props['ref'], 'routes': routes,
                       'station_count': len(set().union(*(set(service['station_ids']) for service, _ in selected))),
                       'original_parts': len(line_parts(old)), 'parts': len(parts),
                       'retained_length_percent': round(100 * geometry.length / old.length, 1),
                       'missing_track_ids': missing})
    return replacements, report


def verify_tiles(archive, stations):
    with archive.open('rb') as file:
        source = MmapSource(file)
        reader = Reader(source)
        zoom_counts = Counter(zxy[0] for zxy, _ in all_tiles(source))
        if sum(zoom_counts.values()) != reader.header()['addressed_tiles_count']:
            raise ValueError('瓦片数量与归档头不一致')
        cache, verified = {}, {}
        for zoom in (12, 14, 16):
            for station in stations:
                lon, lat = station['geometry']['coordinates']
                edge = 1 << zoom
                x = int((lon + 180) / 360 * edge)
                y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * edge)
                key = zoom, x, y
                if key not in cache:
                    tile = reader.get(*key)
                    data = mapbox_vector_tile.decode(gzip.decompress(tile)) if tile else {}
                    cache[key] = {item['properties']['station_id'] for item in data.get('metro_station', {}).get('features', [])}
                if station['properties']['station_id'] not in cache[key]:
                    raise ValueError(f"z{zoom} 缺少站点：{station['properties']['name']}")
            verified[str(zoom)] = len(stations)
    return dict(sorted(zoom_counts.items())), verified


def stage_city(city, staged, candidates, tracks, preferred):
    directory = city_dir(city)
    staged.mkdir(parents=True, exist_ok=True)
    lines = read_json(directory / '地铁/lines.geojson')
    boundary = union_all([shape(feature['geometry']) for feature in read_json(directory / 'boundary.geojson')['features']])
    replacements, report = align_lines(lines, candidates, tracks, boundary, preferred)
    write_json(staged / 'lines.geojson', dict(lines, features=list(replacements.values())), compact=True)
    basemap = read_json(directory / 'basemap.geojson')
    replaced = 0
    for index, feature in enumerate(basemap['features']):
        if feature['properties']['layer'] == 'metro_line':
            basemap['features'][index] = replacements[feature['properties']['line_id']]
            replaced += 1
    if replaced != len(replacements):
        raise ValueError('专题与底图线路数量不一致')
    write_json(staged / 'basemap.geojson', basemap, compact=True)
    del basemap
    manifest = read_json(directory / 'manifest.json')
    # 站序、站点、出入口与边界原样沿用，先用原清单校验其内容。
    mutable = ['basemap.geojson', f"{city['slug']}-z16.pmtiles", '地铁/lines.geojson']
    for name, entry in manifest['files'].items():
        if name not in mutable and fingerprint(directory / name) != entry:
            raise ValueError(f'原始文件与清单不一致：{name}')

    config = schema(city)
    for layer in config['layers']:
        if layer['id'] == 'metro_station':
            layer['features'][0]['min_size'] = 0
    config['sources']['city']['local_path'] = (staged / 'basemap.geojson').as_posix()
    configuration = staged / 'planetiler.yml'
    write_json(configuration, config)
    archive = staged / mutable[1]
    command = ['java', '--enable-native-access=ALL-UNNAMED', '-Xmx5g', '-jar', str(ROOT / '工具/planetiler-0.10.2.jar'),
               str(configuration), '--minzoom=7', '--maxzoom=16', '--threads=8', '--storage=ram', '--mmap_temp=false',
               '--bounds=' + ','.join(map(str, city['geometry'].bounds)), '--tmpdir=' + str(staged / 'tile-work'),
               '--output=' + str(archive), '--force=true', '--loginterval=30s']
    print(f"制包 {city['name']}，共 {len(report)} 条线路记录", flush=True)
    with (staged / '制包运行记录.log').open('w', encoding='utf-8') as log:
        subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    counts, verified = verify_tiles(archive, read_json(directory / '地铁/stations.geojson')['features'])
    for name in mutable:
        manifest['files'][name] = fingerprint(staged / Path(name).name)
    for prefix, name in [('basemap', mutable[0]), ('pmtiles', mutable[1])]:
        for field, value in manifest['files'][name].items():
            manifest[f'{prefix}_{field}'] = value
    manifest['tile_count'] = sum(counts.values())
    manifest['tiles_by_zoom'] = counts
    previous = manifest.setdefault('previous_tile_checks', {})
    for key in ('sample_decoded_tiles', 'metro_point_tile_checks', 'qinhuai_comparison'):
        if key in manifest:
            previous[key] = manifest.pop(key)
    manifest['metro_display'] = {'geometry': 'single_direction', 'station_tiles_verified': verified,
                                 'lines': report}
    config['sources']['city']['local_path'] = (directory / 'basemap.geojson').as_posix()
    write_json(configuration, config)
    write_json(staged / 'manifest.json', manifest)
    print(f"验证 {city['name']}：z12/z14/z16 各 {verified['12']} 站，共 {manifest['tile_count']} 片瓦片", flush=True)


def publish(cities, work):
    updates = []
    validation_path = ROOT / '验证结果.json'
    validation = read_json(validation_path)
    summaries = {row['code']: row for row in validation['cities']}
    for city in cities:
        directory = city_dir(city)
        staged = work / city['code']
        manifest = read_json(staged / 'manifest.json')
        for name in ('basemap.geojson', f"{city['slug']}-z16.pmtiles", '地铁/lines.geojson'):
            if fingerprint(staged / Path(name).name) != manifest['files'][name]:
                raise ValueError(f'校验后暂存文件已改变：{city["name"]} {name}')
            updates.append((staged / Path(name).name, directory / name))
        updates.extend((staged / name, directory / name) for name in ('planetiler.yml', '制包运行记录.log', 'manifest.json'))
        row = summaries[city['code']]
        for name in ('pmtiles_bytes', 'pmtiles_sha256', 'basemap_bytes', 'basemap_sha256', 'tile_count', 'tiles_by_zoom', 'metro_display'):
            row[name] = manifest[name]
    validation['last_metro_alignment'] = {'verified_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                                          'cities': [city['code'] for city in cities]}
    write_json(work / validation_path.name, validation)
    updates.append((work / validation_path.name, validation_path))

    # 先保留每个原件，再替换现有路径；发布失败可用本次备份恢复。
    backups = work / 'before-publish'
    backups.mkdir()
    for _, target in updates:
        backup = backups / target.relative_to(ROOT)
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup)
    written = []
    try:
        for source, target in updates:
            temporary = target.with_suffix(target.suffix + '.metro-align')
            shutil.copy2(source, temporary)
            temporary.replace(target)
            written.append(target)
    except OSError:
        for target in reversed(written):
            shutil.copy2(backups / target.relative_to(ROOT), target)
        raise
    print(f'已发布 {len(cities)} 城，原文件备份于 {backups}', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('cities', nargs='+', choices=CODES)
    parser.add_argument('--run', required=True, help='使用 backed/target/metro-alignment 下的暂存目录名')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    if not args.run.isascii() or not args.run.replace('-', '').isalnum():
        parser.error('暂存目录名只能包含英文字母、数字和连字符')
    work = OUTPUT / args.run
    catalog = {city['code']: city for city in load_cities()}
    cities = [catalog[code] for code in dict.fromkeys(args.cities)]
    if args.publish:
        publish(cities, work)
        return
    index = read_json(ROOT / '原始数据/关系索引.json')
    relations = {route['id']: route for route in index['routes']}
    candidates = {city['code']: route_candidates(city_dir(city), relations) for city in cities}
    tracks = read_tracks({way for lines in candidates.values() for choices in lines.values() for _, ways in choices for way in ways})
    # 跨市线路沿用南京已选方向，让两侧轨道在市界接上。
    nanjing = read_json(city_dir(catalog['320100']) / '地铁/lines.geojson')
    preferred = {feature['properties']['line_id']: feature['properties'].get('display_route_id') for feature in nanjing['features']}
    for city in cities:
        code = city['code']
        stage_city(city, work / code, candidates[code], tracks, preferred)


if __name__ == '__main__':
    main()
