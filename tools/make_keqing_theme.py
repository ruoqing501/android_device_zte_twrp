#!/usr/bin/env python3
import re, sys, zipfile
from pathlib import Path
from PIL import Image, ImageDraw
import make_skyward_theme as sky

CYAN   = "#40C4E8"
STROKE = (185, 168, 232, 255)
HIDE_FASTSCROLL = '<fastscroll linecolor="#00000000" rectcolor="#00000000" w="1" linew="0" rectw="0" recth="0"/>'
KEQING_WLAN_STYLES = '''\t\t<style name="text_wlan_title">
\t\t\t<font resource="font_title" color="%text_color%"/>
\t\t</style>

\t\t<style name="text_wlan_body">
\t\t\t<font resource="font_value" color="%text_color%"/>
\t\t</style>

\t\t<style name="text_value">
\t\t\t<font resource="font_value" color="%value_color%"/>
\t\t</style>

\t\t<style name="text_section">
\t\t\t<font resource="font_value" color="%subtitle_color%"/>
\t\t</style>

\t\t<style name="text_wlan_label">
\t\t\t<font resource="font_label" color="%subtitle_color%"/>
\t\t</style>

\t\t<style name="text_wlan_accent">
\t\t\t<font resource="font_label" color="%accent_color%"/>
\t\t</style>

\t\t<style name="text_wlan_on_accent">
\t\t\t<font resource="font_label" color="#FFFFFF"/>
\t\t</style>

\t\t<style name="text_wlan_on_accent_sub">
\t\t\t<font resource="font_value" color="#FFFFFFCC"/>
\t\t</style>

\t\t<style name="text_wlan_detail_value">
\t\t\t<font resource="font_value" color="%text_color%"/>
\t\t</style>

\t\t<style name="text_wlan_url">
\t\t\t<font resource="font_value" color="%accent_color%"/>
\t\t</style>

\t\t<style name="skyward_hit">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<fill color="#00000000"/>
\t\t</style>

\t\t<style name="skyward_wlan_primary">
\t\t\t<highlight color="%caps_highlight_color%"/>
\t\t\t<image resource="skyward_wlan_primary_half"/>
\t\t\t<font resource="font_label" color="#FFFFFF"/>
\t\t</style>

\t\t<style name="skyward_wlan_secondary">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<image resource="skyward_wlan_secondary_half"/>
\t\t\t<font resource="font_label" color="%accent_color%"/>
\t\t</style>

\t\t<style name="skyward_wlan_danger">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<image resource="skyward_wlan_danger_half"/>
\t\t\t<font resource="font_label" color="#FF7A8A"/>
\t\t</style>

\t\t<style name="skyward_wlan_list">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="#00000000" rectcolor="#00000000" w="1" linew="0" rectw="0" recth="0"/>
\t\t\t<separator color="#00000000" height="0"/>
\t\t\t<background color="#00000000"/>
\t\t\t<font resource="font_label" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t\t<wlanrow rowheight="125" subtitlefont="font_value" subtitlecolor="%value_color%" accentcolor="%accent_color%"/>
\t\t</style>

'''
WLAN_IMAGE_RESOURCES = '''\t\t<image name="skyward_wlan_joined_card" filename="skyward_wlan_joined_card"/>
\t\t<image name="skyward_wlan_primary_half" filename="skyward_wlan_primary_half"/>
\t\t<image name="skyward_wlan_secondary_half" filename="skyward_wlan_secondary_half"/>
\t\t<image name="skyward_wlan_danger_half" filename="skyward_wlan_danger_half"/>
\t\t<image name="skyward_wlan_lock" filename="skyward_wlan_lock" retainaspect="1"/>
\t\t<image name="skyward_wlan_lock_lit" filename="skyward_wlan_lock_lit" retainaspect="1"/>
\t\t<image name="skyward_wlan_round" filename="skyward_wlan_round" retainaspect="1"/>
\t\t<image name="skyward_wlan_round_lit" filename="skyward_wlan_round_lit" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_0" filename="skyward_wlan_fan_0" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_1" filename="skyward_wlan_fan_1" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_2" filename="skyward_wlan_fan_2" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_3" filename="skyward_wlan_fan_3" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_lit_0" filename="skyward_wlan_fan_lit_0" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_lit_1" filename="skyward_wlan_fan_lit_1" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_lit_2" filename="skyward_wlan_fan_lit_2" retainaspect="1"/>
\t\t<image name="skyward_wlan_fan_lit_3" filename="skyward_wlan_fan_lit_3" retainaspect="1"/>
\t\t<image name="skyward_wlan_tag_5g" filename="skyward_wlan_tag_5g" retainaspect="1"/>
\t\t<image name="skyward_wlan_tag_6g" filename="skyward_wlan_tag_6g" retainaspect="1"/>
\t\t<image name="skyward_wlan_tag_24_5" filename="skyward_wlan_tag_24_5" retainaspect="1"/>
\t\t<image name="skyward_wlan_tag_5_6" filename="skyward_wlan_tag_5_6" retainaspect="1"/>
\t\t<image name="skyward_wlan_tag_24_6" filename="skyward_wlan_tag_24_6" retainaspect="1"/>
\t\t<image name="skyward_wlan_tag_24_5_6" filename="skyward_wlan_tag_24_5_6" retainaspect="1"/>
\t\t<image name="skyward_chevron" filename="skyward_chevron" retainaspect="1"/>
\t\t<image name="miuix_switch_true" filename="miuix_switch_true" retainaspect="1"/>
\t\t<image name="miuix_switch_false" filename="miuix_switch_false" retainaspect="1"/>
'''

def hex2rgba(h):
    h = h.lstrip('#')
    if len(h) == 6: h += 'FF'
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4, 6))

def twres_duplicate(rel, data, repo, theme):
    """Return True if the zip entry is already provided by /twres at runtime."""
    if rel.startswith("languages/"):
        # Language XMLs are kept at the zip root only; TWRP patched to fall back.
        return True
    if rel.startswith("fonts/"):
        name = rel[len("fonts/"):]
        for base in (theme / "common/fonts", theme / "extra-languages/fonts",
                     repo / "recovery/root/twres/fonts"):
            cand = base / name
            if cand.is_file() and cand.read_bytes() == data:
                return True
    if rel.startswith("images/"):
        cand = theme / "portrait_hdpi/images" / rel[len("images/"):]
        if cand.is_file() and cand.read_bytes() == data:
            return True
    return False

def chamfer_button(w, h, cut=22, bw=3, stroke=STROKE, canvas_w=None):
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
    w, h = size
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy, r = w // 2, h // 2, 24
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=STROKE, width=3)
    return img

def bolt(size=(72, 108)):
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
    built = root / "out/target/product/NX819J/recovery/root/twres/ui.xml"
    ver = "6"
    if built.exists():
        m = re.search(r"<themeversion>(\d+)</themeversion>", built.read_text())
        if m:
            ver = m.group(1)
    t = t.replace("<themeversion>{themeversion}</themeversion>", f"<themeversion>{ver}</themeversion>")
    for ph, val in [
        ("{statusicons_align}", "%status_centeralign_header_y%"),
        ("{clock_12_pos}", "0"), ("{clock_24_pos}", "0"),
        ("{cpu_pos}", "0"), ("{battery_pos}", "0"),
    ]:
        t = t.replace(ph, val)
    assert not re.search(r"\{[a-z0-9_]+\}", t), "ui.xml 仍有未替换的构建期占位符"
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

    out = []
    for line in t.split('\n'):
        for var, val in [
            ("background_color", "#00000000"),
            ("accent_color", CYAN), ("accent_color_semitransparent", "#40C4E830"),
            ("text_color", "#FFFFFF"), ("text_button_color", "#FFFFFF"),
            ("highlight_color", "#22174180"), ("caps_highlight_color", "#32215C80"),
            ("highlight", CYAN), ("fileselector_linecolor", "#5C4A8F"),
            ("fileselector_highlight_color", "#3D2C6680"),
            ("fastscroll_w", "1"), ("fastscroll_linew", "0"),
            ("fastscroll_rectw", "0"), ("fastscroll_recth", "0"),
            ("indent_right", "1000"),
            ("indent", "64"), ("content_width", "980"),
            ("btn3_col2_x", "398"),
            ("col1_x_header", "278"),
            ("row3_header_y", "120"), ("row4_header_y", "198"),
        ]:
            if f'<variable name="{var}"' in line:
                line = f'\t\t<variable name="{var}" value="{val}"/>'
        out.append(line)
    t = '\n'.join(out)

    t = t.replace('\t\t<image name="logo" filename="logo" retainaspect="1"/>',
                  '\t\t<image name="logo" filename="logo" retainaspect="1"/>\n'
                  '\t\t<image name="background_img" filename="background"/>')
    t = t.replace('\t\t<font name="font_s" filename="RobotoCondensed-Regular.ttf" size="36"/>',
                  '\t\t<font name="font_s" filename="RobotoCondensed-Regular.ttf" size="36"/>\n'
                  '\t\t<font name="font_title" filename="NotoSansCJKsc-Regular.ttf" size="54"/>\n'
                  '\t\t<font name="font_value" filename="NotoSansCJKsc-Regular.ttf" size="34"/>\n'
                  '\t\t<font name="font_label" filename="NotoSansCJKsc-Regular.ttf" size="40"/>', 1)
    t = t.replace('\t</resources>', WLAN_IMAGE_RESOURCES + '\t</resources>', 1)
    t = t.replace('\t\t<variable name="background_color"',
                  '\t\t<variable name="card_color" value="#120C24"/>\n'
                  '\t\t<variable name="subtitle_color" value="#B9A8E8"/>\n'
                  '\t\t<variable name="value_color" value="#A99BD6"/>\n'
                  '\t\t<variable name="background_color"', 1)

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
    t = t.replace('<placement x="0" y="%status_height%"/>', '<placement x="94" y="102"/>')
    shade = '''\t\t\t<fill color="#00000030">
\t\t\t\t<condition var1="tw_simulate_actions" var2="0"/>
\t\t\t\t<placement x="0" y="0" w="%screen_width%" h="%status_height%"/>
\t\t\t</fill>
'''
    assert shade in t
    t = t.replace(shade, '', 1)
    navbar_fill = '''\t\t\t<fill color="#000000">
\t\t\t\t<condition var1="tw_busy" var2="0"/>
\t\t\t\t<placement x="0" y="%navbar_y%" w="%screen_width%" h="%navbar_height%"/>
\t\t\t</fill>
'''
    assert navbar_fill in t
    t = t.replace(navbar_fill, '', 1)
    tab_bar = '''\t\t\t<fill color="%accent_color%">
\t\t\t\t<placement x="0" y="row1_y" w="%screen_width%" h="tab_height"/>
\t\t\t</fill>
'''
    assert tab_bar in t
    t = t.replace(tab_bar, '')
    return t

def main():
    root = Path(sys.argv[1]); out_zip = Path(sys.argv[2])
    theme = root / "bootable/recovery/gui/theme"
    repo = root / "device/nubia/NX819J"
    tmp = Path("/tmp/keqing_theme")
    if tmp.exists():
        import shutil; shutil.rmtree(tmp)
    (tmp / "images").mkdir(parents=True)
    (tmp / "fonts").mkdir()

    portrait = (theme / "common/portrait.xml").read_text()
    log_bg = '''<fill color="%background_color%">
				<placement x="0" y="%row2_header_y%" w="%screen_width%" h="%slideout_bg_height%"/>
			</fill>'''
    assert log_bg in portrait
    portrait = portrait.replace(log_bg, log_bg.replace("%background_color%", "#100A20F2"))
    portrait = re.sub(r'<fill color="%text_color%">(\s*<placement x="[^"]*" y="%row_tab_y%")',
                      r'<fill color="%accent_color%">\1', portrait)
    portrait = portrait.replace('rectcolor="%accent_color%"', 'rectcolor="#40C4E899"')
    portrait = portrait.replace('刻晴 · 霆霓快雨', '刻晴主题')
    term = '<placement x="0" y="%row3_header_y%" w="%screen_width%"'
    assert portrait.count(term) == 2
    portrait = portrait.replace(term, '<placement x="64" y="%row3_header_y%" w="980"')
    ind3 = '<placement x="0" y="%row_tab_y%" w="%tab3_width%" h="%tab_indicator_height%"/>'
    assert portrait.count(ind3) == 2
    portrait = portrait.replace(ind3, '<placement x="180" y="%row_tab_y%" w="%tab3_width%" h="%tab_indicator_height%"/>')
    ind2 = '<placement x="%tab3_col2_x%" y="%row_tab_y%" w="%tab3_width%" h="%tab_indicator_height%"/>'
    assert portrait.count(ind2) == 1
    portrait = portrait.replace(ind2, ind2.replace('x="%tab3_col2_x%"', 'x="540"'))
    dlg = '''<fill color="%background_color%">
				<placement x="%indent%" y="row5_y" w="%content_width%" h="%dialog_height%"/>
			</fill>'''
    assert portrait.count(dlg) == 3
    portrait = portrait.replace(dlg, dlg.replace("%background_color%", "#100A20FF"))
    for _i, _v in enumerate(["0", "%tab5_col2_x%", "%tab5_col3_x%", "%tab5_col4_x%", "%tab5_col5_x%"]):
        _old = f'<placement x="{_v}" y="%row_tab_y%" w="%tab5_width%" h="%tab_indicator_height%"/>'
        assert portrait.count(_old) == 1, _old
        portrait = portrait.replace(_old, f'<placement x="{_i * 216 + 48}" y="%row_tab_y%" w="120" h="%tab_indicator_height%"/>')
    assert portrait.count('linecolor="%fileselector_linecolor%"') == 7
    portrait = portrait.replace('linecolor="%fileselector_linecolor%"', 'linecolor="#00000000"')
    _m0 = portrait.index('<page name="main2">')
    _m1 = portrait.index('</page>', _m0)
    _seg = portrait[_m0:_m1]
    _seg = _seg.replace('x="%indent%"', 'x="29"')
    for _a, _b in [("%row2a_y%", "444"), ("%row8_y%", "764"),
                   ("%row13a_y%", "1084"), ("%row19_y%", "1404")]:
        _seg = _seg.replace(f'y="{_a}"', f'y="{_b}"')
    portrait = portrait[:_m0] + _seg + portrait[_m1:]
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
    # Keqing palette WLAN pages (same Skyward-style structure as skyward theme)
    assert '\t</styles>' in portrait
    portrait = portrait.replace('\t</styles>', KEQING_WLAN_STYLES + '\t</styles>', 1)
    portrait = sky.make_skyward_wlan_pages(portrait)
    for _page in ("wlan", "wlan_password", "wlan_add_name", "wlan_add_security", "wlan_network"):
        _start = portrait.index(f'\t\t<page name="{_page}">')
        _end = portrait.index("\t\t</page>", _start) + len("\t\t</page>")
        _seg = portrait[_start:_end]
        _seg = _seg.replace('style="text_l"', 'style="text_wlan_title"')
        _seg = _seg.replace('style="text_m"', 'style="text_wlan_body"')
        portrait = portrait[:_start] + _seg + portrait[_end:]
    portrait = re.sub(r'<fastscroll\b[^>]*/>', HIDE_FASTSCROLL, portrait)
    ui = make_ui_xml(theme / "portrait_hdpi/ui.xml", root)
    portrait, ui, card_sizes = sky.size_card_resources(portrait, ui)
    (tmp / "portrait.xml").write_text(portrait)
    (tmp / "ui.xml").write_text(ui)

    img_dir = theme / "portrait_hdpi/images"
    for f in img_dir.glob("*.png"):
        # Keep unmodified images byte-identical to /twres/images so they can be
        # omitted from the zip (TWRP's LoadImage falls back to /twres/images).
        (tmp / "images" / f.name).write_bytes(f.read_bytes())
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
    (repo / "themes/keqing/splashteamwin.png").write_bytes(
        (tmp / "images/splashteamwin.png").read_bytes())
    bolt((72, 84)).save(tmp / "images/handle.png")
    (tmp / "images/background.png").write_bytes((repo / "themes/keqing/background.png").read_bytes())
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
    _st = Image.new('RGBA', (312, 128), (0, 0, 0, 0))
    ImageDraw.Draw(_st).rounded_rectangle([36, 32, 275, 95], radius=10, fill=(61, 44, 102, 255))
    _st.save(tmp / "images/tab_3.png")
    for _n in ["sort_asc", "sort_desc", "sort_empty"]:
        _p = tmp / "images" / f"{_n}.png"
        _im = Image.open(_p).convert("RGBA")
        _bb = _im.getbbox()
        if _bb:
            _g = _im.crop(_bb)
            _im = Image.new("RGBA", _im.size, (0, 0, 0, 0))
            _im.paste(_g, ((50 if _n == "sort_asc" else 219), _bb[1]), _g)
            _im.save(_p)

    # Keqing WLAN assets (dark purple cards / cyan accent / lavender stroke)
    sky.configure_palette(True)
    sky.CARD = "#120C24"
    sky.TEXT = "#FFFFFF"
    sky.SUBTITLE = "#B9A8E8"
    sky.VALUE = "#A99BD6"
    sky.ACCENT = CYAN
    sky.CHEVRON = "#8C7BB8"
    sky.ROUND = "#221741"
    sky.ROUND_MARK = "#B9A8E8"
    sky.DANGER = "#FF5C7A"
    sky.OUTLINE = "#5C4A8F"
    sky.TRACK = "#221741"

    def _wlan_card(w, h, fill, radius=40, border=None):
        if not border:
            return sky.squircle((w, h), fill, min(radius, w // 2, h // 2))
        outer = sky.squircle((w, h), border, min(radius, w // 2, h // 2))
        inner = sky.squircle((w - 4, h - 4), fill, max(1, min(radius - 2, (w - 4) // 2, (h - 4) // 2)))
        outer.paste(inner, (2, 2), inner)
        return outer

    for _w, _h in card_sizes:
        _wlan_card(_w, _h, sky.CARD, 40, "#5C4A8F").save(
            tmp / "images" / f"skyward_card_{_w}x{_h}.png")
    _wlan_card(1008, 145, CYAN, 40).save(tmp / "images/skyward_wlan_joined_card.png")
    _wlan_card(492, 120, CYAN, 36).save(tmp / "images/skyward_wlan_primary_half.png")
    _wlan_card(492, 120, sky.CARD, 36, "#5C4A8F").save(tmp / "images/skyward_wlan_secondary_half.png")
    _wlan_card(492, 120, "#3A1626", 36, "#FF7A8A").save(tmp / "images/skyward_wlan_danger_half.png")
    _faint = sky.mix_color(CYAN, "#FFFFFF", 0.35)
    for _level in range(4):
        sky.wlan_fan_image(_level, "#FFFFFF", "#6F5FA0").save(
            tmp / "images" / f"skyward_wlan_fan_{_level}.png")
        sky.wlan_fan_image(_level, "#FFFFFF", _faint).save(
            tmp / "images" / f"skyward_wlan_fan_lit_{_level}.png")
    sky.wlan_lock_image("#B9A8E8").save(tmp / "images/skyward_wlan_lock.png")
    sky.wlan_lock_image("#FFFFFF").save(tmp / "images/skyward_wlan_lock_lit.png")
    sky.wlan_round_image("#221741", "#B9A8E8").save(tmp / "images/skyward_wlan_round.png")
    sky.wlan_round_image("#FFFFFF38", "#FFFFFF").save(tmp / "images/skyward_wlan_round_lit.png")
    _tag_font = repo / "themes/skyward/fonts/MiSansVF.ttf"
    for _key, _label in (("5g", "5G"), ("6g", "6G"), ("24_5", "2.4G/5G"),
                         ("5_6", "5G/6G"), ("24_6", "2.4G/6G"), ("24_5_6", "2.4G/5G/6G")):
        sky.wlan_tag_image(_label, "#B9A8E8", "#1B1236", _tag_font).save(
            tmp / "images" / f"skyward_wlan_tag_{_key}.png")
    _chev = Image.new("RGBA", (30, 48), (0, 0, 0, 0))
    ImageDraw.Draw(_chev).line((6, 6, 22, 24, 6, 42), fill=hex2rgba("#8C7BB8"), width=3, joint="curve")
    _chev.save(tmp / "images/skyward_chevron.png")
    for _selected in (True, False):
        _toggle = Image.new("RGBA", (147, 84), (0, 0, 0, 0))
        _td = ImageDraw.Draw(_toggle)
        _td.rounded_rectangle((1, 1, 145, 82), radius=41,
                              fill=hex2rgba(CYAN if _selected else "#221741"),
                              outline=hex2rgba("#5C4A8F"), width=2)
        _tx = 75 if _selected else 12
        _td.ellipse((_tx, 12, _tx + 60, 72),
                    fill=hex2rgba("#FFFFFF" if _selected else "#B9A8E8"))
        _toggle.save(tmp / "images" / f"miuix_switch_{'true' if _selected else 'false'}.png")

    for f in ["RobotoCondensed-Regular.ttf", "DroidSansMono.ttf"]:
        (tmp / "fonts" / f).write_bytes((theme / "common/fonts" / f).read_bytes())
    for f in (theme / "extra-languages/fonts").glob("*"):
        (tmp / "fonts" / f.name).write_bytes(f.read_bytes())

    (tmp / "languages").mkdir()
    for f in (theme / "common/languages").glob("*.xml"):
        (tmp / f.name).write_bytes(f.read_bytes())
        (tmp / "languages" / f.name).write_bytes(f.read_bytes())
    for f in (theme / "extra-languages/languages").glob("*.xml"):
        (tmp / f.name).write_bytes(f.read_bytes())
        (tmp / "languages" / f.name).write_bytes(f.read_bytes())

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(tmp.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(tmp).as_posix()
            data = f.read_bytes()
            if twres_duplicate(rel, data, repo, theme):
                continue
            z.writestr(rel, data)
    print(f"已生成 {out_zip} ({out_zip.stat().st_size} 字节)")

if __name__ == "__main__":
    main()
