"""从现有城市地铁数据导出网站所需的线路目录与站点关联，不修改源数据或地图包。"""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'map/江苏省地图数据/城市'
TARGET = ROOT / 'frontend/src/lib/basemap/metroCatalog.json'


def sort_ref(ref):
    match = re.fullmatch(r'(S?)(\d+)', ref, re.IGNORECASE)
    return (bool(match[1]), int(match[2]), ref) if match else (True, 9999, ref)


def export():
    catalog = {}
    for directory in sorted(SOURCE.iterdir()):
        lines_file = directory / '地铁/lines.geojson'
        stations_file = directory / '地铁/stations.geojson'
        if not lines_file.is_file() or not stations_file.is_file():
            continue
        code = directory.name.split('-')[0]
        if not re.fullmatch(r'\d{6}', code):
            continue
        lines = json.loads(lines_file.read_text(encoding='utf-8'))['features']
        stations = json.loads(stations_file.read_text(encoding='utf-8'))['features']
        groups, line_refs = {}, {}
        for feature in lines:
            props = feature['properties']
            # 贯通特快沿用既有轨道，不另列一个重复线路选项。
            if props.get('service_type') == 'through_express_service':
                continue
            ref = str(props.get('ref', '')).strip()
            if not ref:
                raise ValueError(f'{directory.name} 存在没有编号的地铁线路')
            line_refs[props['line_id']] = ref
            colour = props.get('colour', '')
            if not re.fullmatch(r'#[0-9a-fA-F]{6}', colour):
                colour = '#7f8b9c'
            # 同城同号的分段合成一个选择项，保留每一段的站点关联。
            groups.setdefault(ref, {'ref': ref, 'colour': colour, 'stationIds': set()})
        associated = set()
        for feature in stations:
            props = feature['properties']
            station_id = props['station_id']
            for line_id in props.get('line_ids', []):
                ref = line_refs.get(line_id)
                if ref:
                    groups[ref]['stationIds'].add(station_id)
                    associated.add(station_id)
        if len(associated) != len(stations):
            raise ValueError(f'{directory.name} 有 {len(stations) - len(associated)} 个站点缺少常规线路关联')
        catalog[code] = [dict(groups[ref], stationIds=sorted(groups[ref]['stationIds']))
                         for ref in sorted(groups, key=sort_ref)]
        print(f'{directory.name}: {len(groups)} 条线路，{len(associated)} 个站点')
    if not catalog:
        raise ValueError('没有找到可导出的城市地铁数据')
    TARGET.write_text(json.dumps(catalog, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    print(f'已生成 {TARGET.relative_to(ROOT)}，{TARGET.stat().st_size} 字节')


if __name__ == '__main__':
    export()
