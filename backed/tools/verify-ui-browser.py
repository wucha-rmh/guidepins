"""在隔离 PostgreSQL、真实后端和生产预览上验证界面调整与地点图片卡片。

先在 frontend 执行 npm run build，确认 backed/target 已有当前后端 JAR；需要 Python playwright、
PostgreSQL 工具和已安装的 Edge、Chrome。不会读取 .env 或连接业务数据库。
"""
from pathlib import Path
import json
import os
import shutil
import struct
import subprocess
import time
import urllib.request
import uuid
import argparse
import base64
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[2]
RESULT = ROOT / "backed" / "target" / ("ui-browser-" + uuid.uuid4().hex[:10])
RESULT.mkdir(parents=True)
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
arguments = argparse.ArgumentParser(description="隔离环境中的界面回归；只验证画面时可跳过业务回归")
arguments.add_argument("--visual-only", action="store_true", help="仅复核三种桌面宽度与地点卡片")
visual_only = arguments.parse_args().visual_only
CITY = "32010000-0000-4000-8000-000000000001"
BASEMAP = ROOT / "map/江苏省地图数据/城市"
SOURCE = next((BASEMAP / "320100-南京市").glob("*.pmtiles"))


def port():
    # Windows 为 Python 分配的临时端口可能落入 Node 无法监听的保留段，使用实际服务运行时探测。
    return int(subprocess.check_output([shutil.which("node"), "-e",
        'const s=require("net").createServer();s.listen(0,"127.0.0.1",()=>{process.stdout.write(String(s.address().port));s.close()})'],
        creationflags=FLAGS, text=True, timeout=10))


def run(command, name):
    with (RESULT / name).open("w", encoding="utf-8") as log:
        subprocess.run(command, cwd=ROOT, stdout=log, stderr=log, check=True,
                       timeout=60, creationflags=FLAGS)


def wait_ready(url, process):
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError(f"测试服务退出：{process.returncode}，详见 {RESULT}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"服务启动超时：{url}")


db_port, api_port, web_port = port(), port(), port()
processes, logs = [], []
started = False
try:
    print(f"验证目录：{RESULT}", flush=True)
    run(["initdb", "-D", str(RESULT / "pg"), "-A", "trust", "-U", "guidepins_test_owner",
         "--no-locale", "--encoding=UTF8"], "initdb.log")
    run(["pg_ctl", "-D", str(RESULT / "pg"), "-l", str(RESULT / "postgres.log"),
         "-o", f"-h 127.0.0.1 -p {db_port}", "-w", "start"], "start.log")
    started = True
    psql = ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", str(db_port),
            "-U", "guidepins_test_owner"]
    run(psql + ["-d", "postgres", "-c", "CREATE DATABASE guidepins_backend_test"], "database.log")
    run(psql + ["-d", "guidepins_backend_test", "-f", str(ROOT / "backed/src/test/resources/postgres/schema.sql")], "schema.log")
    with SOURCE.open("rb") as file:
        header = file.read(127)
    west, south, east, north = [value / 1e7 for value in struct.unpack_from("<iiii", header, 102)]
    seed = RESULT / "seed.sql"
    seed.write_text(f"INSERT INTO city(id,code,name,basemap_path,west,south,east,north) VALUES ('{CITY}','320100','南京','/maps/320100.pmtiles',{west},{south},{east},{north});", encoding="utf-8")
    run(psql + ["-d", "guidepins_backend_test", "-f", str(seed)], "seed.log")
    # 目录使用本机已有的真实 13 城市底图；地点与账号仍为临时测试样例。
    for directory in BASEMAP.iterdir():
        code = directory.name.split("-")[0]
        archive = next(directory.glob("*.pmtiles"), None) if directory.is_dir() else None
        if not code.isdigit() or len(code) != 6 or code == "320100" or not archive:
            continue
        with archive.open("rb") as source:
            bounds = [value / 1e7 for value in struct.unpack_from("<iiii", source.read(127), 102)]
        name = directory.name.split("-", 1)[1].removesuffix("市").replace("'", "''")
        seed.write_text(f"INSERT INTO city(id,code,name,basemap_path,west,south,east,north) VALUES ('{code}00-0000-4000-8000-000000000001','{code}','{name}','/maps/{code}.pmtiles',{','.join(map(str, bounds))});", encoding="utf-8")
        run(psql + ["-d", "guidepins_backend_test", "-f", str(seed)], f"seed-{code}.log")
    env = dict(os.environ, GUIDEPINS_DB_URL=f"jdbc:postgresql://127.0.0.1:{db_port}/guidepins_backend_test",
               GUIDEPINS_DB_USER="guidepins_app", GUIDEPINS_DB_PASSWORD="",
               GUIDEPINS_COOKIE_SECURE="false", GUIDEPINS_SERVER_PORT=str(api_port),
               GUIDEPINS_BASEMAP_ROOT=str(BASEMAP), GUIDEPINS_BACKEND_URL=f"http://127.0.0.1:{api_port}",
               GUIDEPINS_AVATAR_ROOT=str(RESULT / "avatars"), GUIDEPINS_PIN_IMAGE_ROOT=str(RESULT / "pin-images"))
    api_log = (RESULT / "backend.log").open("w", encoding="utf-8"); logs.append(api_log)
    api = subprocess.Popen(["java", "-jar", str(ROOT / "backed/target/guidepins-backend-0.1.0-SNAPSHOT.jar"),
                            "--spring.config.import="], cwd=ROOT, env=env, stdout=api_log, stderr=api_log, creationflags=FLAGS)
    processes.append(api)
    wait_ready(f"http://127.0.0.1:{api_port}/api/cities", api)
    # 生产预览也禁用 dotenv；代理只指向本轮临时后端，避免使用开发者本地连接配置。
    preview_config = RESULT / "preview.config.mjs"
    preview_config.write_text("export default " + json.dumps({"envDir": False, "preview": {"proxy": {
        "/api": {"target": f"http://127.0.0.1:{api_port}", "changeOrigin": True},
        "/maps": {"target": f"http://127.0.0.1:{api_port}", "changeOrigin": True}}}}), encoding="utf-8")
    web_log = (RESULT / "frontend.log").open("w", encoding="utf-8"); logs.append(web_log)
    web = subprocess.Popen([shutil.which("node"), str(ROOT / "frontend/node_modules/vite/bin/vite.js"),
                            "preview", "--config", str(preview_config), "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"],
                           cwd=ROOT / "frontend", env=env, stdout=web_log, stderr=web_log, creationflags=FLAGS)
    processes.append(web)
    origin = f"http://127.0.0.1:{web_port}"
    wait_ready(origin, web)
    summary = {"checks": [], "widths": [1100, 1280, 1440], "scriptErrors": []}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        seed_context = browser.new_context()
        request = seed_context.request

        def write(method, path, data=None):
            csrf = request.get(origin + "/api/auth/csrf").json()["data"]
            response = request.fetch(origin + path, method=method, data=data,
                                     headers={csrf["headerName"]: csrf["token"]})
            assert response.ok, (response.status, response.text())
            return response.json()["data"] if response.body() else None

        account = {"email": "ui-review@example.test", "password": "GuidePins-Test-123!"}
        write("POST", "/api/auth/register", account)
        write("POST", "/api/auth/login", account)
        travel = write("POST", f"/api/cities/{CITY}/maps", {"name": "南京沿河慢慢逛", "visibility": "public"})
        map_id = travel["id"]
        points = []
        for name, lon, lat, description in [
            ("夫子庙", 118.76, 32.02, "从秦淮河畔开始散步，沿着石板路走进老街。傍晚灯亮以后，可以在河边稍作停留。"),
            ("新街口", 118.80, 32.05, None), ("玄武湖", 118.84, 32.08, "留出一段时间沿湖慢走，看看城墙与水面。")]:
            points.append(write("POST", f"/api/maps/{map_id}/pins", {"name": name, "description": description, "longitude": lon, "latitude": lat}))
        empty = write("POST", f"/api/cities/{CITY}/maps", {"name": "待出发的地图", "visibility": "public"})
        map_url = f"{origin}/#/cities/{CITY}/maps/{map_id}"
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda error: summary["scriptErrors"].append(str(error)))

        def check(name):
            summary["checks"].append(name)
            print("通过：" + name, flush=True)

        def ready_map(target=map_url):
            if page.url != target:
                page.goto(target)
            # Hash 参数改变不一定重新读取相同地图；外部 API 布置用例后必须显式刷新。
            page.reload()
            expect(page.get_by_role("button", name="更多地图操作", exact=True)).to_be_enabled(timeout=30000)
            expect(page.locator(".basemap-state")).to_have_count(0)
            expect(page.locator(".map-bottom-note")).to_have_count(0)
            expect(page.locator(".maplibregl-ctrl-attrib")).to_be_visible()
            expect(page.locator(".map-pin-count")).to_contain_text("处地点")
            page.wait_for_timeout(700)

        def click_pin(index):
            # 使用真实画布点击命中图钉，不增加产品测试后门。与 fitBounds 的墨卡托投影一致。
            import math
            frame = page.locator(".basemap-canvas").bounding_box()
            def mercator(pin):
                return ((pin["longitude"] + 180) / 360,
                        (1 - math.asinh(math.tan(math.radians(pin["latitude"]))) / math.pi) / 2)
            coords = [mercator(pin) for pin in points]
            xs, ys = zip(*coords)
            size = min((frame["width"] - 192) / (max(xs) - min(xs)),
                       (frame["height"] - 192) / (max(ys) - min(ys)), 512 * 2 ** 16)
            x, y = coords[index]
            page.mouse.click(frame["x"] + frame["width"] / 2 + (x - (min(xs) + max(xs)) / 2) * size,
                             frame["y"] + frame["height"] / 2 + (y - (min(ys) + max(ys)) / 2) * size - 22)
            expect(page.locator(".place-card:focus h2")).to_have_text(points[index]["name"])

        def no_overflow():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url

        def drag_at(x, y, dx, dy):
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + dx, y + dy, steps=12)
            page.mouse.up()

        def verify_library_cropper(image_file=None, channel='Edge'):
            picker = page.get_by_label('选择头像文件')
            area = page.locator('.avatar-cropper__area')
            image = page.locator('.avatar-cropper__image')
            save = page.get_by_role('button', name='保存头像', exact=True)

            def covered():
                box, original = area.bounding_box(), image.bounding_box()
                assert abs(box['width'] - box['height']) < 1
                assert original['x'] <= box['x'] + 1 and original['y'] <= box['y'] + 1
                assert original['x'] + original['width'] >= box['x'] + box['width'] - 1
                assert original['y'] + original['height'] >= box['y'] + box['height'] - 1

            def photo(width, height, orientation=1):
                data = page.evaluate('''([width,height]) => {
                    const c=document.createElement('canvas'); c.width=width; c.height=height;
                    const x=c.getContext('2d'); x.fillStyle='#e3e7e5'; x.fillRect(0,0,width,height);
                    x.fillStyle='#4b6474'; x.fillRect(0,0,width/2,height/2);
                    return c.toDataURL('image/jpeg'); }''', [width, height])
                picture = base64.b64decode(data.split(',')[1])
                if orientation == 6:
                    exif = b'Exif\x00\x00II\x2a\x00\x08\x00\x00\x00' + struct.pack('<H',1)
                    exif += struct.pack('<HHIHHI',0x112,3,1,6,0,0)
                    picture = picture[:2]+b'\xff\xe1'+struct.pack('>H',len(exif)+2)+exif+picture[2:]
                return {'name':'取景样例.jpg','mimeType':'image/jpeg','buffer':picture}

            for width, height, orientation in [(1200,600,1),(600,1200,1),(800,800,1),(1200,600,6)]:
                picker.set_input_files(photo(width,height,orientation))
                expect(page.locator('.avatar-preview > img')).to_be_visible()
                expect(save).to_be_enabled()
                covered()
                if orientation == 6:
                    assert image.evaluate('el => el.naturalHeight > el.naturalWidth')
                page.locator('.avatar-editor').get_by_role('button',name='取消',exact=True).click()
                expect(area).to_have_count(0)
            picker.set_input_files(image_file or photo(1280,800))
            expect(save).to_be_enabled()
            initial = image.evaluate('el => getComputedStyle(el).transform')
            page.get_by_role('button',name='放大',exact=True).click()
            expect(save).to_be_enabled()
            assert image.evaluate('el => getComputedStyle(el).transform') != initial
            covered()
            box = area.bounding_box()
            before = page.locator('.avatar-preview > img').get_attribute('src')
            page.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2)
            page.mouse.down()
            page.mouse.move(box['x']+1000,box['y']+1000,steps=8)
            page.mouse.up()
            expect(save).to_be_enabled(); covered()
            assert page.locator('.avatar-preview > img').get_attribute('src') != before
            area.hover()
            page.mouse.wheel(0,-120)
            expect(save).to_be_enabled(); covered()
            page.get_by_role('button',name='重置取景',exact=True).click()
            expect(save).to_be_enabled()
            assert image.evaluate('el => getComputedStyle(el).transform') == initial
            stage = page.get_by_role('group',name='头像取景',exact=True)
            stage.focus(); page.keyboard.press('Equal')
            expect(save).to_be_enabled()
            assert image.evaluate('el => getComputedStyle(el).transform') != initial
            page.keyboard.press('0'); expect(save).to_be_enabled()
            page.get_by_role('button',name='放大',exact=True).click()
            expect(save).to_be_enabled(); covered()
            no_overflow()
            page.screenshot(animations='disabled',path=str(RESULT / f'轻量头像取景-{channel}.png'))
            check(channel+'轻量库：横竖方图、EXIF、拖动边界、滚轮和按钮缩放、键盘、重置及取消')
            return page.locator('.avatar-preview > img').evaluate('''async img => {
                await img.decode(); const c=document.createElement('canvas'); c.width=c.height=512;
                c.getContext('2d').drawImage(img,0,0); return c.toDataURL('image/png'); }''')

        def verify_metro_display():
            # 验证真实生产地图的绘制变化，不在产品代码里暴露地图实例或测试入口。
            ready_map(); click_pin(0)
            trigger = page.get_by_role('button', name='显示元素', exact=True)
            trigger.click()
            master = page.get_by_role('button', name='地铁', exact=True)
            chooser = page.get_by_role('button', name='线路', exact=True)
            flyout = page.locator('.map-display-flyout')
            back = page.get_by_role('button', name='返回', exact=True)
            routes = page.locator('.map-display-line')

            def open_lines():
                master.hover()
                chooser.click()

            expect(page.locator('#map-display-panel input')).to_have_count(0)
            expect(routes).to_have_count(0)
            expect(master).to_be_focused()
            expect(master).to_have_attribute('aria-pressed', 'true')
            expect(flyout).to_have_css('opacity', '0')
            expect(flyout).to_have_css('pointer-events', 'none')
            master.hover()
            expect(flyout).to_have_css('opacity', '1')
            metro_box, chooser_box = master.bounding_box(), chooser.bounding_box()
            assert chooser_box['x'] + chooser_box['width'] < metro_box['x']
            page.mouse.move(chooser_box['x'] + chooser_box['width'] / 2,
                            chooser_box['y'] + chooser_box['height'] / 2, steps=12)
            expect(flyout).to_have_css('opacity', '1')
            trigger.hover()
            expect(flyout).to_have_css('opacity', '0')
            canvas = page.locator('.maplibregl-canvas')
            # 暂时只令面板透明，仍保留焦点；比较画布时排除选项颜色变化造成的假阳性。
            screenshot_style = '.map-display-control { opacity: 0 !important; }'
            before = canvas.screenshot(style=screenshot_style, path=str(RESULT / '地铁显示-默认.png'))
            active_colour = master.evaluate('el => getComputedStyle(el).backgroundColor')
            # 点在行内空白和文字处都必须切换，且面板不收起。
            master.click(position={'x': 4, 'y': 20}); page.wait_for_timeout(500)
            expect(master).to_have_attribute('aria-pressed', 'false')
            expect(page.locator('#map-display-panel')).to_be_visible()
            assert master.evaluate('el => getComputedStyle(el).backgroundColor') != active_colour
            master.hover()
            expect(chooser).to_have_count(0)
            expect(routes).to_have_count(0)
            both_off = canvas.screenshot(style=screenshot_style, path=str(RESULT / '地铁显示-全部关闭.png'))
            assert both_off != before, '统一关闭地铁后实际画布应变化'
            master.click()
            trigger.hover()
            expect(flyout).to_have_css('opacity', '0')
            trigger.press('Tab')
            expect(master).to_be_focused()
            expect(flyout).to_have_css('opacity', '1')
            page.keyboard.press('Tab')
            expect(chooser).to_be_focused()
            expect(flyout).to_have_css('opacity', '1')
            chooser.press('Enter')
            expect(master).to_have_count(0)
            expect(back).to_be_focused()
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(15)
            for button in routes.all():
                if button.inner_text() != '3号线':
                    button.click(position={'x': 4, 'y': 20})
                    expect(page.locator('#map-display-panel')).to_be_visible()
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(1)
            third = page.get_by_role('button', name='3号线', exact=True)
            expect(third).to_have_attribute('aria-pressed', 'true')
            page.wait_for_timeout(500)
            only_third = canvas.screenshot(style=screenshot_style, path=str(RESULT / '地铁显示-仅3号线.png'))
            assert only_third != both_off and only_third != before
            back.click()
            expect(master).to_be_focused()
            master.click(); master.click()
            open_lines()
            expect(third).to_have_attribute('aria-pressed', 'true')
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(1)
            third.focus(); page.keyboard.press('Space')
            expect(third).to_have_attribute('aria-pressed', 'false')
            page.keyboard.press('Enter')
            expect(third).to_have_attribute('aria-pressed', 'true')
            expect(page.locator('.place-card h2')).to_have_text(points[0]['name'])
            page.keyboard.press('Escape')
            expect(master).to_be_focused()
            expect(flyout).to_have_css('opacity', '1')
            expect(routes).to_have_count(0)
            expect(trigger).to_have_attribute('aria-expanded', 'true')
            page.keyboard.press('Escape')
            expect(page.locator('#map-display-panel')).to_have_count(0)
            expect(trigger).to_be_focused()
            expect(page.locator('.place-card h2')).to_have_text(points[0]['name'])
            trigger.click()
            open_lines()
            page.get_by_role('button', name='更多地图操作', exact=True).click()
            page.get_by_role('button', name='主城区', exact=True).click()
            expect(page.locator('#map-display-panel')).to_have_count(0)
            trigger.click()
            expect(master).to_be_focused()
            open_lines()
            routes.last.focus(); page.keyboard.press('Tab')
            expect(page.locator('#map-display-panel')).to_have_count(0)
            check('一级侧边悬停、跨按钮间隙、地铁关闭隐藏线路入口、键盘进入、即时多选和逐级返回')

            for code, line_count in [('320200', 5), ('320300', 4), ('320400', 2), ('320600', 2), ('321100', 1)]:
                page.locator('.map-city-switch select').select_option(f'{code}00-0000-4000-8000-000000000001')
                expect(page.get_by_role('button', name='更多地图操作', exact=True)).to_be_enabled(timeout=30000)
                trigger.click()
                open_lines()
                expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(line_count)
                trigger.click()

            # 跨有地铁、无地铁城市及地图重建保留本次选择；失败重试也不能重置。
            page.locator('.map-city-switch select').select_option('32050000-0000-4000-8000-000000000001')
            expect(page.get_by_role('button', name='更多地图操作', exact=True)).to_be_enabled(timeout=30000)
            trigger.click()
            open_lines()
            expect(routes).to_have_count(9)
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(9)
            page.get_by_role('button', name='1号线', exact=True).click()
            page.locator('.map-city-switch select').select_option('32090000-0000-4000-8000-000000000001')
            expect(page.get_by_role('button', name='更多地图操作', exact=True)).to_be_enabled(timeout=30000)
            expect(trigger).to_have_count(0)
            page.route('**/maps/320100.pmtiles*', lambda route: route.fulfill(status=503, body='test failure'))
            page.locator('.map-city-switch select').select_option(CITY)
            expect(page.get_by_role('button', name='重试加载底图', exact=True)).to_be_visible(timeout=30000)
            expect(trigger).to_be_disabled()
            page.unroute('**/maps/320100.pmtiles*')
            page.get_by_role('button', name='重试加载底图', exact=True).click()
            expect(trigger).to_be_enabled(timeout=30000)
            trigger.click()
            open_lines()
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(1)
            expect(third).to_have_attribute('aria-pressed', 'true')
            trigger.click()
            page.goto(map_url)
            expect(page.locator('.map-pin-count')).to_contain_text('处地点')
            expect(trigger).to_be_enabled(timeout=30000)
            trigger.click()
            open_lines()
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(1)
            expect(third).to_have_attribute('aria-pressed', 'true')
            page.reload()
            expect(trigger).to_be_enabled(timeout=30000)
            trigger.click()
            expect(master).to_have_attribute('aria-pressed', 'true')
            open_lines()
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(15)
            for route in routes.all():
                route.click()
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(0)
            back.click()
            master.hover()
            expect(chooser).to_have_count(0)
            expect(master).to_have_attribute('aria-pressed', 'false')
            master.click()
            open_lines()
            expect(page.locator('.map-display-line[aria-pressed="true"]')).to_have_count(15)
            trigger.click()
            check('六城跨城选线保留、刷新及重试、全部停用隐藏入口、总开关恢复全部线路')

        if not visual_only:
            page.goto(origin)
            expect(page.get_by_role("button", name="选择城市", exact=True)).to_be_enabled()
            assert page.locator(".city-select-button").bounding_box()["height"] == 48
            page.get_by_role("button", name="选择城市", exact=True).click()
            expect(page.locator("#city-picker-panel")).to_be_visible()
            page.get_by_role("combobox", name="省份").select_option("32")
            page.locator(".city-choice").filter(has_text="南京").click()
            more = page.get_by_role("button", name="更多地图操作", exact=True)
            urban = page.get_by_role("button", name="主城区", exact=True)
            city_view = page.get_by_role("button", name="查看全市", exact=True)
            expect(more).to_be_visible(timeout=30000)
            expect(urban).to_be_hidden()
            expect(city_view).to_be_hidden()
            more.click()
            expect(page.locator(".map-pin-count")).to_have_count(0)
            expect(urban).to_be_visible()
            city_view.click()
            expect(more).to_have_attribute("aria-expanded", "false")
            expect(more).to_be_focused()
            more.click()
            urban.click()
            expect(more).to_have_attribute("aria-expanded", "false")
            page.locator(".public-map-card").filter(has_text=travel["name"]).click()
            expect(page.locator(".map-pin-count")).to_have_text("3 处地点")
            expect(page.locator(".map-pin-count")).to_be_hidden()
            expect(page.locator(".map-caption")).to_have_count(0)
            more.click()
            expect(page.locator(".map-pin-count")).to_be_visible()
            expect(page.get_by_role("button", name="新增图钉", exact=True)).to_have_count(0)
            page.keyboard.press("Escape")
            expect(page.locator(".map-pin-count")).to_be_hidden()
            expect(page.locator(".pin-list")).to_have_count(0)
            expect(page.locator(".place-card")).to_have_count(0)
            check("首页选城、主城区和全市视野菜单、公共地图、默认无地点列表和卡片")
            ready_map()
            click_pin(0)
            expect(page.locator(".place-card")).to_have_count(1)
            expect(page.locator(".maplibregl-popup")).to_have_count(0)
            expect(page.locator(".map-sidebar .place-card")).to_have_count(0)
            expect(page.locator(".place-description")).to_have_text(points[0]["description"])
            expect(page.locator(".place-image")).to_have_count(0)
            expect(page.get_by_role("button", name="编辑地点", exact=True)).to_have_count(0)
            frame = page.locator(".basemap-canvas").bounding_box()
            card = page.locator(".place-card").bounding_box()
            assert card["width"] == 440
            assert abs(frame["x"] + frame["width"] - card["x"] - card["width"] - 16) <= 1
            zoom_out = page.locator(".maplibregl-ctrl-zoom-out").bounding_box()
            assert card["y"] >= zoom_out["y"] + zoom_out["height"]
            assert page.locator(".floating-pin-area").evaluate("el => el.parentElement === document.body")
            expect(page.locator(".floating-pin-handle")).to_have_count(8)
            drag_at(card["x"] + 118, card["y"] + 20, 36 - card["x"], 20 - card["y"])
            moved = page.locator(".place-card").bounding_box()
            assert moved["x"] < frame["x"] and moved["y"] < frame["y"]
            corner = page.locator(".floating-pin-handle-br").bounding_box()
            drag_at(corner["x"] + 10, corner["y"] + 10, 72, 52)
            resized = page.locator(".place-card").bounding_box()
            assert abs(resized["width"] - moved["width"] - 72) <= 1
            assert abs(resized["height"] - moved["height"] - 52) <= 1
            click_pin(1)
            first = page.locator(".place-card").filter(has=page.get_by_role("heading", name=points[0]["name"], exact=True))
            second = page.locator(".place-card").filter(has=page.get_by_role("heading", name=points[1]["name"], exact=True))
            assert first.bounding_box() == resized
            assert second.bounding_box()["width"] == card["width"]
            expect(second.locator(".place-description,.place-image")).to_have_count(0)
            first.get_by_role("button", name="最小化浮窗").click()
            second.get_by_role("button", name="最小化浮窗").click()
            dock = page.locator(".floating-pin-dock")
            expect(dock.get_by_role("button")).to_have_text([points[1]["name"], points[0]["name"]])
            trigger_box = page.get_by_role("button", name="显示元素", exact=True).bounding_box()
            bottom_button = dock.get_by_role("button").last.bounding_box()
            assert bottom_button["width"] == trigger_box["width"] and bottom_button["height"] == 44
            assert abs(trigger_box["y"] - bottom_button["y"] - bottom_button["height"] - 8) <= 1
            dock.get_by_role("button", name="恢复浮窗 " + points[0]["name"], exact=True).click()
            assert first.bounding_box() == resized
            expect(second).to_be_hidden()
            first.get_by_role("button", name="恢复默认位置和大小").click()
            restored = first.bounding_box()
            assert restored["width"] == card["width"] and restored["x"] == card["x"] and restored["y"] == card["y"]
            page.keyboard.press("Escape")
            expect(first).to_have_count(0)
            assert page.locator(".maplibregl-canvas").evaluate("el => el === document.activeElement")
            click_pin(1)
            expect(dock.get_by_role("button")).to_have_count(0)
            page.keyboard.press("Escape")
            expect(page.locator(".place-card")).to_have_count(0)
            check("全页面独立浮窗、拖动缩放、最小化叠放、恢复和关闭")

            # 通过真实表单登录，保留登录前地图回跳。
            page.goto(origin + "/#/auth?redirect=" + f"/cities/{CITY}/maps/{map_id}")
            expect(page.locator("#account-heading")).to_have_text("登录拾点地图")
            page.get_by_role("button", name="注册", exact=True).click()
            expect(page.locator("#account-heading")).to_have_text("创建账号")
            page.get_by_label("手机号", exact=True).first.check()
            expect(page.locator("#phone-region")).to_be_visible()
            page.get_by_label("邮箱", exact=True).first.check()
            page.get_by_role("button", name="登录", exact=True).first.click()
            page.locator("#auth-identifier").fill(account["email"])
            page.locator("#auth-password").fill("incorrect-password")
            page.locator("form").get_by_role("button", name="登录", exact=True).click()
            expect(page.locator(".form-error")).to_be_visible()
            page.locator("#auth-password").fill(account["password"])
            page.locator("form").get_by_role("button", name="登录", exact=True).click()
            settings = page.locator(".map-settings-panel")
            expect(settings.locator("summary")).to_have_text("管理地图", timeout=15000)
            expect(page.locator("#managed-map-name")).to_be_hidden()
            settings.locator("summary").click()
            expect(page.locator("#managed-map-name")).to_have_value(travel["name"])
            check("登录注册模式、手机号切换、错误提示、真实登录与地图回跳")
            ready_map(); click_pin(0)
            page.get_by_role("button", name="编辑地点", exact=True).click()
            expect(page.locator(".place-card h2")).to_have_text("编辑图钉")
            expect(page.locator(".place-card .pin-editing-panel")).to_be_visible()
            expect(page.locator(".map-sidebar .pin-editing-panel")).to_have_count(0)
            expect(page.locator("#pin-editing-name")).to_have_value(points[0]["name"])
            # 浏览点击不打断编辑草稿。
            frame = page.locator(".basemap-canvas").bounding_box()
            page.mouse.click(frame["x"] + frame["width"] - 100, frame["y"] + frame["height"] - 100)
            expect(page.locator("#pin-editing-name")).to_have_value(points[0]["name"])
            updated_description = points[0]["description"] + "\n出发前记得看看天气。"
            page.locator("#pin-editing-description").fill(updated_description)
            picture = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j7x0AAAAASUVORK5CYII=")
            page.locator("#pin-editing-image").set_input_files(
                {"name": "地点图片.png", "mimeType": "image/png", "buffer": picture})
            expect(page.locator(".pin-image-preview")).to_have_js_property("naturalWidth", 1)
            preview_url = page.locator(".pin-image-preview").get_attribute("src")
            assert preview_url.startswith("blob:")
            page.set_viewport_size({"width": 1000, "height": 760})
            expect(page.locator("#pin-editing-description")).to_have_value(updated_description)
            expect(page.locator(".pin-image-preview")).to_have_attribute("src", preview_url)
            page.get_by_role("button", name="恢复默认位置和大小").click()
            expect(page.locator(".pin-image-preview")).to_have_attribute("src", preview_url)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("button", name="保存图钉", exact=True).click()
            expect(page.locator(".place-card h2")).to_have_text(points[0]["name"], timeout=15000)
            loaded_image = page.get_by_role("img", name=points[0]["name"] + "的图片")
            expect(loaded_image).to_be_visible()
            expect(loaded_image).to_have_js_property("naturalWidth", 1)
            image_url = loaded_image.get_attribute("src")
            assert image_url.startswith("/api/maps/") and "/image?v=" in image_url
            expect(page.locator(".place-description")).to_have_text(updated_description)
            page.screenshot(path=str(RESULT / "桌面地点图片卡片.png"))
            check("图钉图片上传、本地预览、浮窗草稿保留及在线图片读取")
            page.locator(".sidebar-toggle").click()
            expect(page.locator(".map-sidebar")).to_be_hidden()
            page.get_by_role("button", name="编辑地点", exact=True).click()
            expect(page.locator(".map-sidebar")).to_be_hidden()
            assert page.locator("#pin-editing-name").evaluate("el => el === document.activeElement")
            expect(page.locator(".pin-image-preview")).to_have_attribute("src", image_url)
            page.locator(".pin-editing-panel").get_by_role("button", name="取消", exact=True).click()
            expect(page.locator(".place-card h2")).to_have_text(points[0]["name"])
            page.get_by_role("button", name="关闭地点详情", exact=True).click()
            expect(page.get_by_role("button", name="新增图钉", exact=True)).to_have_count(0)
            more.click()
            page.get_by_role("button", name="新增图钉", exact=True).click()
            expect(more).to_have_attribute("aria-expanded", "false")
            frame = page.locator(".basemap-canvas").bounding_box()
            page.mouse.click(frame["x"] + frame["width"] * .36, frame["y"] + frame["height"] / 2)
            expect(page.locator("#pin-editing-name")).to_be_visible()
            page.locator("#pin-editing-name").fill("临时歇脚点")
            page.get_by_role("button", name="保存图钉", exact=True).click()
            expect(page.locator(".place-card h2")).to_have_text("临时歇脚点")
            expect(page.locator(".map-pin-notice")).to_have_text("图钉已添加。")
            expect(page.locator(".map-pin-notice")).to_have_text("", timeout=5000)
            page.get_by_role("button", name="编辑地点", exact=True).click()
            page.get_by_role("button", name="删除图钉", exact=True).click()
            page.locator(".pin-editing-confirm").get_by_role("button", name="确认删除", exact=True).click()
            expect(page.locator(".map-pin-count")).to_have_text("3 处地点")
            expect(page.locator(".place-card")).to_have_count(0)
            check("侧栏收起时浮窗编辑、取消、新增与删除")

            page.locator(".sidebar-toggle").click()
            if page.locator(".map-settings-panel").get_attribute("open") is None:
                page.locator(".map-settings-panel summary").click()
            page.locator("#managed-map-name").fill("南京沿河慢慢逛 · 已核对")
            page.get_by_role("button", name="保存名称", exact=True).click()
            expect(page.locator(".current-map-name")).to_have_text("南京沿河慢慢逛 · 已核对")
            page.get_by_role("link", name="个人主页", exact=True).click()
            page.get_by_role("link", name="我的地图", exact=True).click()
            expect(page.locator("#new-map-name")).to_be_hidden()
            page.locator(".sidebar-disclosure summary").filter(has_text="新建地图").click()
            expect(page.locator("#new-map-name")).to_be_visible()
            page.locator(".owned-map-card").filter(has_text="已核对").click()
            expect(page.locator(".map-pin-count")).to_have_text("3 处地点")
            page.route("**/offline", lambda route: route.fulfill(status=503, content_type="application/json", body=json.dumps({"code": 503, "message": "测试下载失败", "data": None})))
            page.get_by_role("button", name="下载离线地图", exact=True).click()
            expect(page.locator(".offline-error")).to_contain_text("测试下载失败")
            page.unroute("**/offline")
            check("地图重命名、个人主页与我的地图、离线下载入口错误反馈")

            # 长文本及 HTML 均以文本显示，卡片在自己的滚动区中阅读。
            long_name = "玄武湖边的一段很长很长的城市散步记录" * 5
            long_description = "沿湖慢慢走，停下来看看水面。\n" * 60 + "<script>window.uiInjected=true</script>"
            third = points[2]
            write("PATCH", f"/api/maps/{map_id}/pins/{third['id']}", {"name": long_name, "description": long_description, "longitude": third["longitude"], "latitude": third["latitude"]})
            points[2] = {**third, "name": long_name}
            ready_map(); click_pin(2)
            card = page.locator(".place-card").bounding_box(); canvas = page.locator(".basemap-canvas").bounding_box()
            assert card["y"] >= canvas["y"] and card["y"] + card["height"] <= canvas["y"] + canvas["height"]
            assert page.locator(".place-card-body").evaluate("el => el.scrollHeight > el.clientHeight")
            assert page.evaluate("window.uiInjected") is None
            page.get_by_role("button", name="最小化浮窗").click()
            restore = page.get_by_role("button", name="恢复浮窗 " + long_name, exact=True)
            label = restore.locator(".floating-pin-restore-label > span")
            expect(label).to_have_css("text-overflow", "clip")
            assert label.evaluate("el => el.scrollWidth > el.clientWidth")
            restore.hover()
            page.wait_for_function("""() => {
                const label = document.querySelector('.floating-pin-restore:hover .floating-pin-restore-label > span')
                return label && new DOMMatrix(getComputedStyle(label).transform).m41 < -6
            }""")
            assert restore.bounding_box()["width"] == page.get_by_role("button", name="显示元素", exact=True).bounding_box()["width"]
            page.locator(".close-map").click()
            expect(page.locator(".place-card")).to_have_count(0)
            expect(page.locator(".floating-pin-dock")).to_have_count(0)
            page.goto(f"{origin}/#/cities/{CITY}/maps/{empty['id']}")
            expect(page.locator(".map-empty-note")).to_be_visible()
            check("长标题裁切及悬停滚动、卡片内部滚动、文本注入、切换与空地图")
            points[2] = third
            write("PATCH", f"/api/maps/{map_id}/pins/{third['id']}", {"name": third['name'], "description": third['description'], "longitude": third['longitude'], "latitude": third['latitude']})

            overlap = write("POST", f"/api/maps/{map_id}/pins", {"name": "新街口另一处歇脚点", "description": None,
                            "longitude": points[1]['longitude'], "latitude": points[1]['latitude']})
            points.append(overlap)
            ready_map(); click_pin(1); click_pin(3); click_pin(1)
            expect(page.locator(".place-card")).to_have_count(2)
            write("DELETE", f"/api/maps/{map_id}/pins/{overlap['id']}")
            points.pop()
            check("完全重叠图钉重复点击轮换，独立浮窗不重复创建")

            # 在第二个浏览器复核地图点选链路，避免只在开发浏览器中成立。
            chrome = playwright.chromium.launch(channel="chrome", headless=True)
            chrome_context = chrome.new_context(viewport={"width": 1280, "height": 900})
            edge_page = page
            page = chrome_context.new_page()
            page.on("pageerror", lambda error: summary["scriptErrors"].append(str(error)))
            page.route(lambda url: url.endswith(image_url), lambda route: route.fulfill(status=404))
            verify_metro_display()
            ready_map(); click_pin(0)
            expect(page.locator(".place-description")).to_have_text(updated_description)
            expect(page.locator(".place-image")).to_have_count(0)
            check("Chrome 图片加载失败时仍显示地点说明")

            phone = chrome.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
            page = phone.new_page()
            ready_map()
            expect(page.locator(".map-sidebar")).to_be_hidden()
            click_pin(0)
            phone_card = page.locator(".place-card").bounding_box()
            phone_frame = page.locator(".basemap-canvas").bounding_box()
            assert abs(phone_frame["y"] + phone_frame["height"] - phone_card["y"] - phone_card["height"] - 104) <= 1
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
            expect(page.locator(".place-image")).to_have_js_property("naturalWidth", 1)
            grip = page.locator(".floating-pin-handle-tm").bounding_box()
            x = round(grip["x"] + grip["width"] / 2)
            y = round(grip["y"] + grip["height"] / 2)
            touch = phone.new_cdp_session(page)
            touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
            for step in range(1, 9):
                touch.send("Input.dispatchTouchEvent", {"type": "touchMove",
                           "touchPoints": [{"x": x, "y": y - step * 10}]})
            touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            resized_phone = page.locator(".place-card").bounding_box()
            assert abs(resized_phone["height"] - phone_card["height"] - 80) <= 2
            assert abs(resized_phone["y"] + resized_phone["height"] - phone_card["y"] - phone_card["height"]) <= 1
            page.screenshot(path=str(RESULT / "窄屏地点图片卡片.png"))
            chrome.close(); page = edge_page
            check("390 像素窄屏底部卡片、触摸调整高度和图片加载")

        if not visual_only:
            # 独立个人页面承接账号操作，先核对登录、回跳与状态边界。
            ready_map()
            original_map = page.url
            page.get_by_role('link', name='个人主页', exact=True).click()
            expect(page.locator('.personal-page-heading h1')).to_have_text('个人主页')
            expect(page.locator('.personal-account-identity')).to_have_text(account['email'])
            expect(page.locator('.personal-menu')).to_have_count(0)
            page.reload()
            expect(page.locator('.personal-account-identity')).to_have_text(account['email'])
            page.get_by_role('link', name='返回地图', exact=True).click()
            expect(page).to_have_url(original_map)
            page.get_by_role('link', name='个人主页', exact=True).click()
            page.route('**/api/auth/me', lambda route: route.fulfill(status=503, content_type='application/json',
                body=json.dumps({'code':503, 'message':'测试会话读取失败', 'data':None})))
            page.reload()
            expect(page.locator('.personal-page-state')).to_contain_text('测试会话读取失败')
            expect(page.locator('.personal-content')).to_have_count(0)
            page.unroute('**/api/auth/me')
            page.locator('.personal-page-state').get_by_role('button', name='重新检查登录状态', exact=True).click()
            expect(page.locator('.personal-account-identity')).to_have_text(account['email'])
            check('个人主页入口、原地图回跳、直链刷新、会话读取失败隐藏资料及恢复')

            guest_browser = playwright.chromium.launch(channel='chrome', headless=True)
            guest_context = guest_browser.new_context(viewport={'width':1280, 'height':900})
            guest_page = guest_context.new_page()
            guest_page.on('pageerror', lambda error: summary['scriptErrors'].append(str(error)))
            guest_page.goto(origin + '/#/me')
            expect(guest_page.locator('#auth-identifier')).to_be_visible()
            expect(guest_page.locator('.personal-content')).to_have_count(0)
            guest_page.get_by_role('link', name='先随意逛逛 →', exact=True).click()
            expect(guest_page.locator('.city-select-button')).to_be_visible()
            # 访客从地图头像进入时，登录返回个人主页后仍可回到该地图。
            guest_page.goto(map_url)
            expect(guest_page.get_by_role('button', name='更多地图操作', exact=True)).to_be_enabled(timeout=30000)
            guest_page.get_by_role('link', name='个人主页', exact=True).click()
            expect(guest_page.locator('#auth-identifier')).to_be_visible()
            guest_page.get_by_role('link', name='先随意逛逛 →', exact=True).click()
            expect(guest_page).to_have_url(map_url)
            guest_page.get_by_role('link', name='个人主页', exact=True).click()
            guest_page.locator('#auth-identifier').fill(account['email'])
            guest_page.locator('#auth-password').fill(account['password'])
            guest_page.locator('form').get_by_role('button', name='登录', exact=True).click()
            expect(guest_page.locator('.personal-account-identity')).to_have_text(account['email'])
            edge_page = page; page = guest_page
            verify_library_cropper(channel='Chrome')
            page = edge_page
            guest_page.get_by_role('link', name='返回地图', exact=True).click()
            expect(guest_page).to_have_url(map_url)
            guest_page.goto(origin + '/#/me')
            expect(guest_page.locator('.personal-account-identity')).to_have_text(account['email'])
            guest_page.get_by_role('link', name='我的地图', exact=True).click()
            expect(guest_page.locator('.city-select-button')).to_be_visible()
            assert 'tab=mine' in guest_page.url
            guest_page.get_by_role('link', name='个人主页', exact=True).click()
            guest_page.route('**/api/auth/logout', lambda route: route.fulfill(status=503, content_type='application/json',
                body=json.dumps({'code':503, 'message':'测试退出失败', 'data':None})))
            guest_page.get_by_role('button', name='退出登录', exact=True).click()
            expect(guest_page.locator('.personal-content')).to_have_count(0)
            expect(guest_page.locator('.personal-page-state')).to_contain_text('退出未确认')
            guest_page.unroute('**/api/auth/logout')
            guest_page.locator('.personal-page-state').get_by_role('button', name='重试退出', exact=True).click()
            expect(guest_page.locator('.city-select-button')).to_be_visible()
            guest_page.goto(origin + '/#/me')
            expect(guest_page.locator('#auth-identifier')).to_be_visible()
            guest_context.close()
            guest_browser.close()
            check('Chrome访客个人主页登录回跳、先随意逛逛可返回地图或选城、退出失败隐藏资料及重试退出')

            # 使用浏览器画布生成测试照片，验证预览与真实上传，不写入用户账号。
            data_url = page.evaluate('''() => {
                const c = document.createElement('canvas'); c.width = 1280; c.height = 800;
                const x = c.getContext('2d'); x.scale(2,2); x.fillStyle = '#e3e7e5'; x.fillRect(0,0,640,400);
                x.fillStyle = '#4b6474'; x.beginPath(); x.arc(320,200,150,0,Math.PI*2); x.fill();
                x.fillStyle = '#fffefa'; x.font = '500 160px Microsoft YaHei'; x.textAlign='center'; x.textBaseline='middle'; x.fillText('拾',320,205);
                return c.toDataURL('image/png'); }''')
            image_bytes = base64.b64decode(data_url.split(',')[1])
            image_file = {"name": "城市头像.png", "mimeType": "image/png", "buffer": image_bytes}
            page.goto(origin)
            expect(page.locator('.personal-center-trigger--signed-in')).to_be_visible()
            page.get_by_role("link", name="个人主页", exact=True).click()
            expected_avatar = verify_library_cropper(image_file)
            page.evaluate("window.dispatchEvent(new Event('focus'))")
            page.wait_for_timeout(300)
            expect(page.locator(".avatar-preview > img")).to_be_visible()
            page.get_by_role("button", name="保存头像", exact=True).click()
            expect(page.locator(".avatar-editor .form-success")).to_contain_text("头像已保存")
            expect(page.locator(".personal-center-trigger img")).to_be_visible()
            assert page.locator(".personal-center-trigger img").evaluate("el => el.complete && el.naturalWidth === 512")
            assert page.evaluate('''async expected => {
                const original=new Image(); original.src=expected; await original.decode();
                const saved=await createImageBitmap(await (await fetch('/api/auth/avatar')).blob());
                if(saved.width!==512 || saved.height!==512) return false;
                const c=document.createElement('canvas'); c.width=c.height=512; const x=c.getContext('2d');
                x.drawImage(original,0,0); const a=x.getImageData(0,0,512,512).data;
                x.clearRect(0,0,512,512); x.drawImage(saved,0,0); const b=x.getImageData(0,0,512,512).data;
                saved.close(); return a.every((value,index)=>value===b[index]); }''', expected_avatar)
            check('轻量库输出512像素，实际服务端头像与当前预览逐像素一致')
            first_key = request.get(origin + "/api/auth/me").json()["data"]["avatarPath"]
            assert (RESULT / "avatars" / first_key).is_file()
            page.reload()
            expect(page.locator(".personal-center-trigger img")).to_be_visible()
            page.get_by_role("link", name="个人主页", exact=True).click()
            page.get_by_label("选择头像文件").set_input_files(image_file)
            expect(page.locator(".avatar-preview > img")).to_be_visible()
            page.route("**/api/auth/avatar", lambda route: route.fulfill(status=503, content_type="application/json",
                body=json.dumps({"code": 503, "message": "测试头像保存失败", "data": None})))
            page.get_by_role("button", name="保存头像", exact=True).click()
            expect(page.locator(".avatar-editor .form-error")).to_contain_text("测试头像保存失败")
            assert request.get(origin + "/api/auth/me").json()["data"]["avatarPath"] == first_key
            expect(page.locator(".avatar-preview > img")).to_be_visible()
            page.unroute("**/api/auth/avatar")
            page.get_by_role("button", name="保存头像", exact=True).click()
            expect(page.locator(".avatar-editor .form-success")).to_contain_text("头像已保存")
            second_key = request.get(origin + "/api/auth/me").json()["data"]["avatarPath"]
            assert first_key != second_key and not (RESULT / "avatars" / first_key).exists()
            assert len(list((RESULT / "avatars").glob("*.png"))) == 1
            check("头像预览、文件选择器焦点复核、真实保存、刷新读取、失败保留旧图和替换清理")

            csrf = request.get(origin + "/api/auth/csrf").json()["data"]
            oversized = request.post(origin + "/api/auth/avatar", headers={csrf['headerName']: csrf['token']},
                multipart={"file": {"name": "large.png", "mimeType": "image/png", "buffer": bytes(5 * 1024 * 1024 + 1)}})
            assert oversized.status == 413 and oversized.json()["code"] == 413
            page.get_by_label("选择头像文件").set_input_files({"name": "wrong.txt", "mimeType": "text/plain", "buffer": b"invalid"})
            expect(page.locator(".avatar-editor .form-error")).to_contain_text("JPEG")
            page.get_by_label("选择头像文件").set_input_files(image_file)
            expect(page.locator(".avatar-preview > img")).to_be_visible()
            held = []
            page.route("**/api/auth/avatar", lambda route: held.append(route))
            page.get_by_role("button", name="保存头像", exact=True).click()
            expect(page.get_by_role("button", name="正在保存…", exact=True)).to_be_disabled()
            for _ in range(100):
                if held:
                    break
                page.wait_for_timeout(50)
            assert held
            page.get_by_role("button", name="退出登录", exact=True).click()
            held.pop().fulfill(status=200, content_type="application/json", body=json.dumps({"code": 200, "message": "操作成功", "data": request.get(origin + '/api/auth/me').json()['data']}))
            page.unroute("**/api/auth/avatar")
            expect(page.locator(".personal-center-trigger img")).to_have_count(0)
            other = {"email": "avatar-other@example.test", "password": account['password']}
            write("POST", "/api/auth/register", other)
            page.goto(origin + "/#/auth")
            page.locator("#auth-identifier").fill(other['email']); page.locator("#auth-password").fill(other['password'])
            page.locator("form").get_by_role("button", name="登录", exact=True).click()
            expect(page.locator(".city-select-button")).to_be_visible()
            page.get_by_role("link", name="个人主页", exact=True).click()
            expect(page.locator(".personal-account-identity")).to_have_text(other['email'])
            expect(page.locator(".personal-center-trigger img")).to_have_count(0)
            page.get_by_label("选择头像文件").set_input_files(image_file)
            expect(page.locator(".avatar-preview > img")).to_be_visible()
            page.locator(".avatar-editor").get_by_role("button", name="取消", exact=True).click()
            expect(page.locator(".avatar-preview > img")).to_have_count(0)
            check("真实HTTP上传超限、错误文件提示、退出丢弃迟到结果、切换账号及取消预览")

            page.goto(origin)
            page.route("**/api/cities", lambda route: route.fulfill(status=503, content_type="application/json", body=json.dumps({"code": 503, "message": "测试城市失败", "data": None})))
            page.reload(); page.locator(".city-select-button").click()
            expect(page.locator(".city-picker-feedback")).to_contain_text("测试城市失败")
            page.unroute("**/api/cities")
            page.get_by_role("button", name="重新加载", exact=True).click()
            expect(page.locator(".city-picker-province select")).to_be_visible()
            page.locator(".city-picker-province select").select_option('32')
            expect(page.locator(".city-choice")).to_have_count(13)
            page.keyboard.press('Escape')
            assert page.locator('.city-select-button').evaluate('el => el === document.activeElement')
            page.route("**/api/cities", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"code": 200, "message": "查询成功", "data": []})))
            page.reload(); page.locator(".city-select-button").click()
            expect(page.locator("#city-picker-panel")).to_contain_text("暂无可选城市")
            page.unroute("**/api/cities")
            page.goto(origin + '/#/?tab=mine'); page.reload(); page.locator('.city-select-button').click()
            page.locator('.city-choice').filter(has_text='南京').click()
            expect(page.locator('#new-map-name')).to_be_visible()
            check("选城13市、错误重试、空目录、Escape焦点恢复及我的地图跳转")

        # 最后一轮统一截取实际生产页面；此处不再使用模拟数据接口。
        visual_context = browser.new_context(viewport={"width": 1440, "height": 900})
        owner_page = page
        page = visual_context.new_page()
        page.on("pageerror", lambda error: summary["scriptErrors"].append(str(error)))
        verify_metro_display()
        if visual_only:
            chrome = playwright.chromium.launch(channel='chrome', headless=True)
            edge_page = page
            chrome_context = chrome.new_context(viewport={'width': 1280, 'height': 900})
            page = chrome_context.new_page()
            page.on('pageerror', lambda error: summary['scriptErrors'].append(str(error)))
            verify_metro_display()
            chrome.close(); page = edge_page
        for width in summary["widths"]:
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(origin); expect(page.locator(".city-select-button")).to_be_enabled(); no_overflow()
            page.screenshot(animations="disabled", path=str(RESULT / f"首页-{width}.png"))
            page.locator('.city-select-button').click()
            expect(page.locator('#city-picker-panel')).to_be_visible()
            panel_box = page.locator('#city-picker-panel').bounding_box()
            trigger_box = page.locator('.city-select-button').bounding_box()
            assert abs(panel_box['x'] - trigger_box['x']) <= 1
            assert panel_box['y'] >= trigger_box['y'] + trigger_box['height']
            assert panel_box['y'] >= 0 and panel_box['y'] + panel_box['height'] <= 900
            assert not page.locator('dialog').count()
            no_overflow()
            page.screenshot(animations="disabled", path=str(RESULT / f"选城-{width}.png"))
            page.keyboard.press('Escape')
            page.goto(origin + "/#/auth"); expect(page.locator("#account-heading")).to_have_text("登录拾点地图"); no_overflow()
            page.screenshot(animations="disabled", path=str(RESULT / f"认证-{width}.png"))
            ready_map(); no_overflow(); click_pin(0)
            page.get_by_role('button', name='显示元素', exact=True).click()
            control_box = page.locator('.map-display-control').bounding_box()
            attribution_box = page.locator('.maplibregl-ctrl-attrib').bounding_box()
            frame_box = page.locator('.basemap-viewport').bounding_box()
            assert control_box['y'] + control_box['height'] < attribution_box['y']
            for level in ('显示元素', '地铁线路'):
                panel_box = page.locator('#map-display-panel').bounding_box()
                assert panel_box['y'] >= frame_box['y']
                assert panel_box['x'] >= frame_box['x']
                assert panel_box['x'] + panel_box['width'] <= frame_box['x'] + frame_box['width']
                assert panel_box['x'] + panel_box['width'] < control_box['x']
                assert abs(panel_box['y'] + panel_box['height'] - control_box['y'] - control_box['height']) <= 1
                page.screenshot(animations='disabled', path=str(RESULT / f'{level}-面板-{width}.png'))
                if level == '显示元素':
                    assert panel_box['width'] < 110
                    page.get_by_role('button', name='地铁', exact=True).hover()
                    chooser = page.get_by_role('button', name='线路', exact=True)
                    expect(page.locator('.map-display-flyout')).to_have_css('opacity', '1')
                    chooser_box = chooser.bounding_box()
                    assert frame_box['x'] <= chooser_box['x'] and chooser_box['x'] + chooser_box['width'] <= panel_box['x']
                    page.screenshot(animations='disabled', path=str(RESULT / f'线路侧边-面板-{width}.png'))
                    chooser.click()
            page.keyboard.press('Escape')
            page.keyboard.press('Escape')
            page.screenshot(animations="disabled", path=str(RESULT / f"地点摘要-{width}.png"))
            page.screenshot(animations="disabled", path=str(RESULT / f"地点详情-{width}.png"))
            size_before = page.locator(".basemap-canvas").bounding_box()["width"]
            page.locator(".sidebar-toggle").click()
            expect(page.locator(".map-sidebar")).to_be_hidden()
            page.wait_for_timeout(250)
            assert page.locator(".basemap-canvas").bounding_box()["width"] > size_before
            no_overflow()
        page = owner_page
        if not visual_only:
            # 使用最初账号的会话截取独立个人页面，不改变当前页面的另一个账号。
            avatar_context = browser.new_context(storage_state=seed_context.storage_state(), viewport={"width": 1440, "height": 900})
            avatar_page = avatar_context.new_page(); avatar_page.goto(origin)
            expect(avatar_page.locator('.personal-center-trigger img')).to_be_visible()
            avatar_page.get_by_role('link', name='个人主页', exact=True).click()
            expect(avatar_page.locator('.personal-account-identity')).to_have_text(account['email'])
            for width in summary['widths']:
                avatar_page.set_viewport_size({'width':width, 'height':900})
                assert avatar_page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                expect(avatar_page.get_by_role('button', name='更换头像', exact=True)).to_be_visible()
                avatar_page.screenshot(animations='disabled', path=str(RESULT / f'个人主页-{width}.png'))
            avatar_page.screenshot(animations="disabled", path=str(RESULT / '头像-已保存.png'))
            avatar_page.get_by_label('选择头像文件').set_input_files(image_file)
            expect(avatar_page.locator('.avatar-preview > img')).to_be_visible()
            for width in summary['widths']:
                avatar_page.set_viewport_size({'width':width,'height':900})
                assert avatar_page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                avatar_page.locator('.avatar-crop-workspace').scroll_into_view_if_needed()
                box=avatar_page.locator('.avatar-cropper__area').bounding_box()
                assert abs(box['width']-box['height'])<1
                avatar_page.screenshot(animations='disabled',path=str(RESULT/f'轻量头像取景-{width}.png'))
            avatar_page.screenshot(animations="disabled", path=str(RESULT / '头像-预览.png'))
            avatar_context.close()
            expected_image = request.get(origin + '/api/auth/avatar').body()
            api.terminate(); api.wait(timeout=15)
            api = subprocess.Popen(['java', '-jar', str(ROOT / 'backed/target/guidepins-backend-0.1.0-SNAPSHOT.jar'), '--spring.config.import='],
                cwd=ROOT, env=env, stdout=api_log, stderr=api_log, creationflags=FLAGS)
            processes.append(api)
            wait_ready(f'http://127.0.0.1:{api_port}/api/cities', api)
            reopened = request.get(origin + '/api/auth/avatar')
            assert reopened.ok and reopened.body() == expected_image
            check('后端进程重启后头像文件与数据库引用仍可读取')
            ready_map(); click_pin(0)
            page.get_by_role("link", name="个人主页", exact=True).click()
            page.get_by_role("button", name="退出登录", exact=True).click()
            expect(page.locator("#managed-map-name")).to_have_count(0)
            expect(page.locator(".place-card")).to_have_count(0)
        check("1100/1280/1440布局与画布伸缩" if visual_only else "1100/1280/1440布局、画布伸缩、退出登录清空权限与地点信息")
        assert not summary["scriptErrors"], summary["scriptErrors"]
        browser.close()
    (RESULT / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)

finally:
    for process in reversed(processes):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()
    for log in logs:
        log.close()
    if started:
        run(["pg_ctl", "-D", str(RESULT / "pg"), "-m", "fast", "-w", "stop"], "stop.log")
