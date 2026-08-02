#!/usr/bin/env python3
# 刻晴"霆霓快雨"主题包生成器 v4:以官方主题为底,逐项叠加设计效果
#   1) 全屏紫电边框背景(bg_frame)
#   2) 页面/列表背景透明,露出背景图
#   3) 去头部色条/状态栏遮罩(头部 logo 保留)
#   4) 切角描边按钮 + 青色勾选控件
#   5) 其余(键盘/导航/图标/字体)全部保持官方
# 用法: python3 tools/make_keqing_theme.py <twrp源码根目录> <输出zip>
import re, sys, zipfile
from pathlib import Path
from PIL import Image, ImageDraw

CYAN   = "#40C4E8"
STROKE = (185, 168, 232, 255)

def hex2rgba(h):
    h = h.lstrip('#')
    if len(h) == 6: h += 'FF'
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4, 6))

def chamfer_button(w, h, cut=22, bw=3, stroke=STROKE, canvas_w=None):
    # canvas_w: 画布保持官方原宽,描边图案居中绘制,按钮视觉缩小但仍居中
    cw = canvas_w or w
    img = Image.new('RGBA', (cw, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ox = (cw - w) // 2
    pts = [(ox + cut, 0), (ox + w - cut, 0), (ox + w - 1, cut), (ox + w - 1, h - cut),
           (ox + w - cut, h - 1), (ox + cut, h - 1), (ox, h - cut), (ox, cut)]
    d.polygon(pts, outline=stroke, width=bw)
    return img

def checkbox(size=(72, 96)):
    w, h = size
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = [10, 24, w - 10, h - 24]
    d.rounded_rectangle(m, radius=8, fill=hex2rgba(CYAN))
    d.line([(m[0]+11, (m[1]+m[3])//2), (m[0]+19, m[3]-11), (m[2]-9, m[1]+9)],
           fill=hex2rgba("#16102A"), width=5, joint='curve')
    return img

def checkbox_off(size=(72, 96)):
    # 未选中:透明底 + 描边浅紫线框,与切角按钮风格一致
    w, h = size
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([10, 24, w - 11, h - 25], radius=8, outline=STROKE, width=3)
    return img

def radio(size=(72, 96)):
    w, h = size
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy, r = w // 2, h // 2, 24
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=hex2rgba(CYAN), width=4)
    d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=hex2rgba(CYAN))
    return img

def radio_off(size=(72, 96)):
    # 未选中:描边浅紫空心圆
    w, h = size
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy, r = w // 2, h // 2, 24
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=STROKE, width=3)
    return img

def bolt(size=(72, 108)):
    # 霆霓闪电:列表项图标 + slidervalue 手柄,青色填充浅紫描边
    w, h = size
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sx, sy = w / 72, h / 108
    pts = [(46, 8), (20, 60), (34, 60), (26, 100), (54, 44), (39, 44), (52, 8)]
    pts = [(x * sx, y * sy) for x, y in pts]
    d.polygon(pts, fill=STROKE, outline=hex2rgba(CYAN))
    return img

def make_ui_xml(src_ui: str, root: Path) -> str:
    t = Path(src_ui).read_text()
    # themeversion 构建期占位符必须替换
    built = root / "out/target/product/sm88XX/recovery/root/twres/ui.xml"
    ver = "6"
    if built.exists():
        m = re.search(r"<themeversion>(\d+)</themeversion>", built.read_text())
        if m:
            ver = m.group(1)
    t = t.replace("<themeversion>{themeversion}</themeversion>", f"<themeversion>{ver}</themeversion>")
    # 其余构建期占位符也必须替换,否则 GUI 解析为 0,状态栏时间/电量/CPU
    # 全部堆到左上角重叠(与构建产物 out/.../twres/ui.xml 保持一致)
    for ph, val in [
        ("{statusicons_align}", "%status_centeralign_header_y%"),
        ("{clock_12_pos}", "0"), ("{clock_24_pos}", "0"),
        ("{cpu_pos}", "0"), ("{battery_pos}", "0"),
    ]:
        t = t.replace(ph, val)
    assert not re.search(r"\{[a-z0-9_]+\}", t), "ui.xml 仍有未替换的构建期占位符"
    # tabs_backup 两标签(备份/选项)槽位 0/360→180/540,组在屏内居中
    _tb = '''<placement x="0" y="%row1_y%" w="%tab3_width%" h="%tab_height%"/>
				<text>{@tab_backup=BACKUP}</text>'''
    assert _tb in t
    t = t.replace(_tb, _tb.replace('x="0"', 'x="180"'), 1)
    _tb2 = '''<placement x="%tab3_col2_x%" y="%row1_y%" w="%tab3_width%" h="%tab_height%"/>
				<text>{@tab_options=OPTIONS}</text>'''
    assert _tb2 in t
    t = t.replace(_tb2, _tb2.replace('x="%tab3_col2_x%"', 'x="540"'), 1)
    t = t.replace('<author>TeamWin</author>', '<author>ruoqing501</author>')
    t = t.replace('<title>Backup Naowz</title>', '<title>刻晴主题</title>')
    t = t.replace('<description>Default basic theme</description>',
                  '<description>原神刻晴主题 - 霆霓紫电</description>')

    # 配色:背景透明 + 青色 accent
    out = []
    for line in t.split('\n'):
        for var, val in [
            ("background_color", "#00000000"),
            ("accent_color", CYAN), ("accent_color_semitransparent", "#40C4E830"),
            ("text_color", "#FFFFFF"), ("text_button_color", "#FFFFFF"),
            ("highlight_color", "#22174180"), ("caps_highlight_color", "#32215C80"),
            ("highlight", CYAN), ("fileselector_linecolor", "#5C4A8F"),
            ("fileselector_highlight_color", "#3D2C6680"),
            ("fastscroll_rectw", "8"),
            ("indent_right", "1000"),
            # 内容整体右移,避开背景图左竖框线;右缘 1044 不变
            ("indent", "64"), ("content_width", "980"),
            # indent 变大后排序标签三槽位改为 64/398/732,保持间隙均匀
            ("btn3_col2_x", "398"),
            # 标头文字随 logo 右移(184→278);标头整体下移 30
            ("col1_x_header", "278"),
            ("row3_header_y", "120"), ("row4_header_y", "198"),
        ]:
            if f'<variable name="{var}"' in line:
                line = f'\t\t<variable name="{var}" value="{val}"/>'
        out.append(line)
    t = '\n'.join(out)

    # 背景图资源
    t = t.replace('\t\t<image name="logo" filename="logo" retainaspect="1"/>',
                  '\t\t<image name="logo" filename="logo" retainaspect="1"/>\n'
                  '\t\t<image name="background_img" filename="background"/>')

    # 模板:全屏背景图置顶,去头部色条/Logo/状态栏遮罩
    tpl_anchor = '\t\t<template name="page">\n\t\t\t<background color="%background_color%"/>\n'
    assert tpl_anchor in t, "page 模板锚点未找到"
    t = t.replace(tpl_anchor, tpl_anchor + '''
\t\t\t<image>
\t\t\t\t<image resource="background_img"/>
\t\t\t\t<placement x="0" y="0" w="%screen_width%" h="%screen_height%"/>
\t\t\t</image>
''', 1)
    accent_fill = '''\t\t\t<fill color="%accent_color%">
\t\t\t\t<placement x="0" y="0" w="%screen_width%" h="%header_height%"/>
\t\t\t</fill>
'''
    assert accent_fill in t
    t = t.replace(accent_fill, '', 1)
    # 头部 logo 保留(版本号左侧,用户要求显示);logo 右移 94,
    # 配合 col1_x_header 184→278,logo+标题整体在屏内居中
    t = t.replace('<placement x="0" y="%status_height%"/>', '<placement x="94" y="102"/>')
    shade = '''\t\t\t<fill color="#00000030">
\t\t\t\t<condition var1="tw_simulate_actions" var2="0"/>
\t\t\t\t<placement x="0" y="0" w="%screen_width%" h="%status_height%"/>
\t\t\t</fill>
'''
    assert shade in t
    t = t.replace(shade, '', 1)
    # 底部导航栏黑色背景去掉,露出背景图
    navbar_fill = '''\t\t\t<fill color="#000000">
\t\t\t\t<condition var1="tw_busy" var2="0"/>
\t\t\t\t<placement x="0" y="%navbar_y%" w="%screen_width%" h="%navbar_height%"/>
\t\t\t</fill>
'''
    assert navbar_fill in t
    t = t.replace(navbar_fill, '', 1)
    # 设置页 5 个标签图标后面的青色实底条去掉(撞色难看),图标改描边紫
    tab_bar = '''\t\t\t<fill color="%accent_color%">
\t\t\t\t<placement x="0" y="row1_y" w="%screen_width%" h="tab_height"/>
\t\t\t</fill>
'''
    assert tab_bar in t
    t = t.replace(tab_bar, '')  # tabs/tabs_settings 两处都要删
    return t

def main():
    root = Path(sys.argv[1]); out_zip = Path(sys.argv[2])
    theme = root / "bootable/recovery/gui/theme"
    repo = root / "device/zte/sm88XX"
    tmp = Path("/tmp/keqing_theme")
    if tmp.exists():
        import shutil; shutil.rmtree(tmp)
    (tmp / "images").mkdir(parents=True)
    (tmp / "fonts").mkdir()

    # 文本:官方 ui.xml(改配色/模板) + 官方 portrait.xml(含全部扩展页)
    portrait = (theme / "common/portrait.xml").read_text()
    # 日志覆盖页(slideout/terminalcommand)背景跟随 %background_color%=全透明,
    # 日志直接叠在主界面上无法阅读;改为深紫近不透明底
    log_bg = '''<fill color="%background_color%">
				<placement x="0" y="%row2_header_y%" w="%screen_width%" h="%slideout_bg_height%"/>
			</fill>'''
    assert log_bg in portrait
    portrait = portrait.replace(log_bg, log_bg.replace("%background_color%", "#100A20F2"))
    # 设置页当前标签指示条:白色→主题青色,与图标/按钮配色统一
    portrait = re.sub(r'<fill color="%text_color%">(\s*<placement x="[^"]*" y="%row_tab_y%")',
                      r'<fill color="%accent_color%">\1', portrait)
    # 滚动条:实心青块→细半透明青条(rectw 已在 ui.xml 缩到 8)
    portrait = portrait.replace('rectcolor="%accent_color%"', 'rectcolor="#40C4E899"')
    # 主题中心按钮文案:刻晴主题
    portrait = portrait.replace('刻晴 · 霆霓快雨', '刻晴主题')
    # 终端页:全宽终端文字会压住背景左竖框线,与全局内容对齐(64/980)
    term = '<placement x="0" y="%row3_header_y%" w="%screen_width%"'
    assert portrait.count(term) == 2
    portrait = portrait.replace(term, '<placement x="64" y="%row3_header_y%" w="980"')
    # 备份标签组居中:指示条跟随槽位 180/540(Encryption 条件页签保持 720)
    ind3 = '<placement x="0" y="%row_tab_y%" w="%tab3_width%" h="%tab_indicator_height%"/>'
    assert portrait.count(ind3) == 2
    portrait = portrait.replace(ind3, '<placement x="180" y="%row_tab_y%" w="%tab3_width%" h="%tab_indicator_height%"/>')
    ind2 = '<placement x="%tab3_col2_x%" y="%row_tab_y%" w="%tab3_width%" h="%tab_indicator_height%"/>'
    assert portrait.count(ind2) == 1
    portrait = portrait.replace(ind2, ind2.replace('x="%tab3_col2_x%"', 'x="540"'))
    # 弹窗对话框(存储位置/WLAN 等):底从透明改深紫不透明
    dlg = '''<fill color="%background_color%">
				<placement x="%indent%" y="row5_y" w="%content_width%" h="%dialog_height%"/>
			</fill>'''
    assert portrait.count(dlg) == 3
    portrait = portrait.replace(dlg, dlg.replace("%background_color%", "#100A20FF"))
    # 设置页标签指示条:从整槽宽缩成图标下短横(槽 216,条 120 居中)
    for _i, _v in enumerate(["0", "%tab5_col2_x%", "%tab5_col3_x%", "%tab5_col4_x%", "%tab5_col5_x%"]):
        _old = f'<placement x="{_v}" y="%row_tab_y%" w="%tab5_width%" h="%tab_indicator_height%"/>'
        assert portrait.count(_old) == 1, _old
        portrait = portrait.replace(_old, f'<placement x="{_i * 216 + 48}" y="%row_tab_y%" w="120" h="%tab_indicator_height%"/>')
    # 滚动条轨道线去掉(和滑块、背景框线挤在一起显脏),只留滑块
    assert portrait.count('linecolor="%fileselector_linecolor%"') == 7
    portrait = portrait.replace('linecolor="%fileselector_linecolor%"', 'linecolor="#00000000"')
    # 主页(main2):按钮行距均匀并整体下移(444/764/1084/1404),底部不留大片空白;
    # 左槽位 indent(64)→29,描边按钮对与屏幕水平居中(右侧 540 不动)
    _m0 = portrait.index('<page name="main2">')
    _m1 = portrait.index('</page>', _m0)
    _seg = portrait[_m0:_m1]
    _seg = _seg.replace('x="%indent%"', 'x="29"')
    for _a, _b in [("%row2a_y%", "444"), ("%row8_y%", "764"),
                   ("%row13a_y%", "1084"), ("%row19_y%", "1404")]:
        _seg = _seg.replace(f'y="{_a}"', f'y="{_b}"')
    portrait = portrait[:_m0] + _seg + portrait[_m1:]
    # 删除各页底部说明文字(主题中心/扩展菜单/ROM下载/分区提取;源已被构建清理时跳过)
    for _t in ["默认主题:恢复内置样式", "提示:应用主题需已解密内部存储",
               "ROM 下载:直链下载刷机包到", "分区提取:从官方 OTA 包提取",
               "下载文件保存到 内部存储/Download", "下载完成后到 安装 页面选择刷入",
               "镜像输出到 内部存储/Download", "提取后到 安装 页选 Install Image"]:
        _i = portrait.find(_t)
        if _i < 0:
            continue
        _s = portrait.rfind('<text style="text_m">', 0, _i)
        _e = portrait.index('</text>', portrait.index('</text>', _i) + 7) + 7
        if portrait[_e:_e+1] == '\n':
            _e += 1
        portrait = portrait[:_s] + portrait[_e:]
    (tmp / "portrait.xml").write_text(portrait)
    (tmp / "ui.xml").write_text(make_ui_xml(theme / "portrait_hdpi/ui.xml", root))

    # 图片:官方资源打底,替换定制件
    img_dir = theme / "portrait_hdpi/images"
    for f in img_dir.glob("*.png"):
        Image.open(f).save(tmp / "images" / f.name)
    # 图标统一配色:灰白系→描边浅紫,原厂蓝→主题青,进度轨道→暗紫
    def tint(p, rgb):
        im = Image.open(p).convert("RGBA")
        px = im.load()
        for yy in range(im.height):
            for xx in range(im.width):
                r, g, b, a = px[xx, yy]
                if a:
                    px[xx, yy] = (rgb[0], rgb[1], rgb[2], a)
        im.save(p)
    cyan_rgb = hex2rgba(CYAN)
    for n in ["tab_general", "tab_timezone", "tab_display", "tab_vibration", "tab_language",
              "back", "home", "console", "kb_hide", "kb_show", "backspace", "shift",
              "shift_fill", "space", "kb_arrow_up", "kb_arrow_down", "kb_arrow_left",
              "kb_arrow_right", "folder", "sort_asc", "sort_desc", "cursor",
              "unlock_icon", "slider", "splashteamwin"]:
        tint(tmp / "images" / f"{n}.png", STROKE)
    for n in ["file", "slider_used",
              "progress_fill"] + [f"indeterminate{i:03d}" for i in range(2, 13)]:
        tint(tmp / "images" / f"{n}.png", cyan_rgb)
    # 回车键:青底+深紫勾,与勾选框选中态一致(避免平铺成色块)
    _p = tmp / "images" / "enter.png"
    _im = Image.open(_p).convert("RGBA")
    _px = _im.load()
    for _y in range(_im.height):
        for _x in range(_im.width):
            _r, _g, _b, _a = _px[_x, _y]
            if _a:
                _px[_x, _y] = (hex2rgba("#16102A")[:3] + (_a,)) if _r > 200 else (cyan_rgb[:3] + (_a,))
    _im.save(_p)
    for _n, _bg in [("fab_selectfolder", (61, 44, 102)), ("slider_touch", STROKE[:3])]:
        _p = tmp / "images" / f"{_n}.png"
        _im = Image.open(_p).convert("RGBA")
        _px = _im.load()
        for _y in range(_im.height):
            for _x in range(_im.width):
                _r, _g, _b, _a = _px[_x, _y]
                if _a:
                    _px[_x, _y] = (cyan_rgb[:3] + (_a,)) if _r > 200 else (_bg + (_a,))
        _im.save(_p)
    # 进度条:轨道=切角描边线框,填充=青色切角块内嵌(不再实心色棒)
    _pe = Image.new('RGBA', (1008, 64), (0, 0, 0, 0))
    _d = ImageDraw.Draw(_pe)
    _d.polygon([(16, 1), (992, 1), (1006, 16), (1006, 48), (992, 62), (16, 62), (1, 48), (1, 16)],
               outline=STROKE, width=2)
    _pe.save(tmp / "images/progress_empty.png")
    _pf = Image.new('RGBA', (1008, 64), (0, 0, 0, 0))
    _d = ImageDraw.Draw(_pf)
    _d.polygon([(12, 8), (996, 8), (1000, 14), (1000, 50), (996, 56), (12, 56), (8, 50), (8, 14)],
               fill=cyan_rgb)
    _pf.save(tmp / "images/progress_fill.png")
    tint(tmp / "images/tab_4.png", (61, 44, 102, 255))
    # 浅紫 splashteamwin 供 splash 使用,构建期由 keqing_splash() 收进 ramdisk
    (repo / "themes/keqing/splashteamwin.png").write_bytes(
        (tmp / "images/splashteamwin.png").read_bytes())
    bolt((72, 84)).save(tmp / "images/handle.png")
    (tmp / "images/background.png").write_bytes((repo / "themes/keqing/background.png").read_bytes())
    # 底部横线两端超出竖框线(左 28/右 1031),截掉超出部分(含斜角);
    # 只擦紫色框线像素,保留右下角白色闪电图案和底纹点
    _bg = Image.open(tmp / "images/background.png").convert("RGB")
    _px = _bg.load()
    def _isframe(p):
        r, g, b = p
        return b > 140 and r < 210 and g < 210 and (r + g + b) > 380
    _xs = list(range(0, 28)) + list(range(30, 48)) + list(range(1032, _bg.width))
    for _y in range(1830, _bg.height):
        for _x in _xs:
            if _isframe(_px[_x, _y]):
                _ry = _y - 100
                while _ry > 0 and _isframe(_px[_x, _ry]):
                    _ry -= 50
                _px[_x, _y] = _px[_x, max(0, _ry)]
    _bg.save(tmp / "images/background.png")
    chamfer_button(420, 120, canvas_w=504).save(tmp / "images/main_button.png")
    chamfer_button(420, 90, canvas_w=504).save(tmp / "images/main_button_half_height.png")
    chamfer_button(840, 90, canvas_w=1008).save(tmp / "images/main_button_half_height_full_width.png")
    checkbox().save(tmp / "images/checkbox_true.png")
    checkbox_off().save(tmp / "images/checkbox_false.png")
    radio().save(tmp / "images/radio_true.png")
    radio_off().save(tmp / "images/radio_false.png")
    # 排序标签组(tab_3):槽位 312x128 内画 240x64 暗紫圆角块(与原版同高),
    # 组视觉缩小居中;排序箭头升序靠左、降序靠右,均收进新块内
    _st = Image.new('RGBA', (312, 128), (0, 0, 0, 0))
    ImageDraw.Draw(_st).rounded_rectangle([36, 32, 275, 95], radius=10, fill=(61, 44, 102, 255))
    _st.save(tmp / "images/tab_3.png")
    for _n in ["sort_asc", "sort_desc", "sort_empty"]:
        _p = tmp / "images" / f"{_n}.png"
        _im = Image.open(_p).convert("RGBA")
        _bb = _im.getbbox()
        if _bb:
            # 升序箭头放块内左侧,降序放右侧(右 219/左 50,块范围 36..275)
            _g = _im.crop(_bb)
            _im = Image.new("RGBA", _im.size, (0, 0, 0, 0))
            _im.paste(_g, ((50 if _n == "sort_asc" else 219), _bb[1]), _g)
            _im.save(_p)

    # 字体:官方全套
    for f in ["RobotoCondensed-Regular.ttf", "DroidSansMono.ttf"]:
        (tmp / "fonts" / f).write_bytes((theme / "common/fonts" / f).read_bytes())
    for f in (theme / "extra-languages/fonts").glob("*"):
        (tmp / "fonts" / f.name).write_bytes(f.read_bytes())

    # 语言文件:语言列表由 LoadLanguageListDir 扫描 customlanguages 根目录
    # (不递归),必须放 zip 根目录;字符串加载从 zip 读 languages/ 子目录
    (tmp / "languages").mkdir()
    for f in (theme / "common/languages").glob("*.xml"):
        (tmp / f.name).write_bytes(f.read_bytes())
        (tmp / "languages" / f.name).write_bytes(f.read_bytes())
    for f in (theme / "extra-languages/languages").glob("*.xml"):
        (tmp / f.name).write_bytes(f.read_bytes())
        (tmp / "languages" / f.name).write_bytes(f.read_bytes())

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(tmp.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(tmp))
    print(f"已生成 {out_zip} ({out_zip.stat().st_size} 字节)")

if __name__ == "__main__":
    main()
