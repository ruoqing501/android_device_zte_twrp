#!/usr/bin/env python3
import re
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = "#F2F2F7"
CARD = "#FFFFFF"
TEXT = "#1D1D1F"
SUBTITLE = "#8E8E93"
VALUE = "#6E6E73"
ACCENT = "#277AF7"
BUTTON = "#E9E9EE"
BUTTON_TEXT = "#1D1D1F"
TRACK = "#D1D1D6"
DANGER = "#E0383E"
DANGER_CONTAINER = "#FDECEA"
CHEVRON = "#AEAEB2"
OUTLINE = "#D1D1D6"
DIVIDER = "#E5E5EA"
ICON_NAMES = (
    "install", "backup", "restore", "mount", "wipe", "gear", "power", "globe",
    "clock", "terminal", "usb", "usb_drive", "layers", "phone", "lock", "more",
    "folder", "log", "shield", "wlan", "battery",
)
ALIASES = {"settings": "gear", "advanced": "more", "reboot": "power"}


def rgba(value):
    value = value.lstrip("#")
    if len(value) == 6:
        value += "FF"
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4, 6))


def rounded(size, color, radius):
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle(
        (1, 1, size[0] - 2, size[1] - 2), radius=radius, fill=rgba(color)
    )
    return image


def squircle(size, color, radius):
    import math

    scale = 2
    width, height = size
    radius = min(radius, width // 2, height // 2)
    image = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
    points = []
    corners = (
        (width - radius, radius, -90, 0),
        (width - radius, height - radius, 0, 90),
        (radius, height - radius, 90, 180),
        (radius, radius, 180, 270),
    )
    for cx, cy, start, end in corners:
        for index in range(25):
            angle = math.radians(start + (end - start) * index / 24)
            c, s = math.cos(angle), math.sin(angle)
            x = cx + radius * math.copysign(abs(c) ** 0.5, c)
            y = cy + radius * math.copysign(abs(s) ** 0.5, s)
            points.append((round(x * scale), round(y * scale)))
    ImageDraw.Draw(image).polygon(points, fill=rgba(color))
    return image.resize(size, Image.Resampling.LANCZOS)


def tint(path, color):
    image = Image.open(path).convert("RGBA")
    pixels = image.load()
    ink = rgba(color)
    for y in range(image.height):
        for x in range(image.width):
            alpha = pixels[x, y][3]
            if alpha:
                pixels[x, y] = (*ink[:3], alpha)
    image.save(path)


def check_icon(selected):
    image = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if selected:
        draw.ellipse((12, 12, 84, 84), fill=rgba(ACCENT))
        draw.line((31, 49, 43, 61, 67, 36), fill="white", width=6, joint="curve")
    else:
        draw.ellipse((15, 15, 81, 81), outline=rgba(ACCENT), width=6)
    return image


def radio_icon(selected):
    image = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
    if selected:
        ImageDraw.Draw(image).line((24, 47, 42, 65, 73, 29), fill=rgba(ACCENT), width=8, joint="curve")
    return image


def replace_variables(xml):
    values = {
        "background_color": BG,
        "accent_color": ACCENT,
        "accent_color_semitransparent": f"{ACCENT}4D",
        "text_color": TEXT,
        "text_button_color": BUTTON_TEXT,
        "text_success_color": "#248A3D",
        "text_fail_color": DANGER,
        "highlight_color": "#00000012",
        "caps_highlight_color": "#0000001A",
        "error": DANGER,
        "highlight": ACCENT,
        "fileselector_linecolor": "#00000000",
        "fileselector_highlight_color": "#00000008",
        "fileselector_highlight_font_color": TEXT,
        "fileselector_separatorheight": "0",
        "fileselector_spacing": "32",
        "partitionlist_spacing": "32",
        "slidervalue_lineh": "8",
        "slidervalue_sliderw": "56",
        "slidervalue_sliderh": "56",
        "input_height": "120",
        "fastscroll_rectw": "6",
        "fastscroll_recth": "96",
        "fastscroll_w": "24",
        "fastscroll_linew": "0",
        "col1_x_header": "78",
        "row3_header_y": "240",
        "row4_header_y": "345",
        "row21_y": "1536",
        "row21a_y": "1568",
        "row22_y": "1600",
        "row22a_y": "1632",
        "row23_y": "1664",
        "row23a_y": "1696",
        "row24_y": "1728",
        "row24a_y": "1760",
        "row25_y": "1792",
        "navbar_y": "1920",
    }

    def shift_row(match):
        name, value = match.group(1), int(match.group(2))
        return f'<variable name="{name}" value="{value + 144}"/>'

    xml = re.sub(r'<variable name="(row(?:\d+[a-z]?|_tab)_y)" value="(\d+)"/>', shift_row, xml)
    xml = re.sub(r'<variable name="(tab_y)" value="(\d+)"/>', shift_row, xml)
    output = []
    for line in xml.splitlines():
        for name, value in values.items():
            if f'<variable name="{name}"' in line:
                line = f'\t\t<variable name="{name}" value="{value}"/>'
                break
        output.append(line)
    xml = "\n".join(output) + "\n"
    return xml.replace(
        '\t\t<variable name="background_color"',
        f'\t\t<variable name="card_color" value="{CARD}"/>\n'
        f'\t\t<variable name="subtitle_color" value="{SUBTITLE}"/>\n'
        '\t\t<variable name="background_color"',
        1,
    )


def template_block(xml, name):
    match = re.search(rf'\t\t<template name="{name}">.*?\t\t</template>\n', xml, re.S)
    assert match, name
    return match


def make_ui_xml(source, root):
    xml = Path(source).read_text()
    built = root / "out/target/product/sm88XX/recovery/root/twres/ui.xml"
    version = "6"
    if built.exists():
        match = re.search(r"<themeversion>(\d+)</themeversion>", built.read_text())
        if match:
            version = match.group(1)
    replacements = {
        "{themeversion}": version,
        "{statusicons_align}": "%status_centeralign_header_y%",
        "{clock_12_pos}": "86",
        "{clock_24_pos}": "86",
        "{cpu_pos}": "540",
        "{battery_pos}": "0",
    }
    for placeholder, value in replacements.items():
        xml = xml.replace(placeholder, value)
    xml = xml.replace(
        '<placement x="%tw_cpu_pos_x%" y="%row1_header_y%"/>',
        '<placement x="%tw_cpu_pos_x%" y="%row1_header_y%" placement="5"/>',
    )
    assert not re.search(r"\{[a-z0-9_]+\}", xml), "ui.xml 仍有未替换的构建期占位符"
    xml = xml.replace("<author>TeamWin</author>", "<author>kirklin / ruoqing501</author>")
    xml = xml.replace("<title>Backup Naowz</title>", "<title>Skyward</title>")
    xml = xml.replace(
        "<description>Default basic theme</description>",
        "<description>Skyward layout with Miuix HyperOS components</description>",
    )
    xml = re.sub(
        r'<font name="(font_l|font_m|font_s|keylabel|keylabel-small|keylabel-longpress)" filename="RobotoCondensed-Regular.ttf" size="\d+"/>',
        lambda m: f'<font name="{m.group(1)}" filename="MiSansVF.ttf" size="{m.group(0).split("size=\"")[1]}',
        xml,
    )
    xml = xml.replace('filename="MiSansVF.ttf" size="54"/>', 'filename="MiSansVF.ttf" size="96"/>')
    xml = xml.replace('filename="MiSansVF.ttf" size="42"/>', 'filename="MiSansVF.ttf" size="51"/>')
    xml = xml.replace('filename="MiSansVF.ttf" size="36"/>', 'filename="MiSansVF.ttf" size="42"/>')
    xml = xml.replace('<font name="fixed" filename="DroidSansMono.ttf"', '<font name="fixed" filename="KirkMono-Regular.ttf"')
    xml = xml.replace(
        '\t\t<font name="fixed"',
        '\t\t<font name="font_status" filename="MiSansVF.ttf" size="42"/>\n'
        '\t\t<font name="font_value" filename="MiSansVF.ttf" size="42"/>\n'
        '\t\t<font name="font_compact" filename="MiSansVF.ttf" size="38"/>\n'
        '\t\t<font name="fixed"',
        1,
    )
    resources = ['\t\t<image name="skyward_list_card" filename="skyward_list_card"/>',
                 '\t\t<image name="skyward_console_card" filename="skyward_console_card"/>',
                 '\t\t<image name="skyward_compact_console_card" filename="skyward_compact_console_card"/>',
                 '\t\t<image name="skyward_tab_card" filename="skyward_tab_card"/>',
                 '\t\t<image name="skyward_value_track" filename="skyward_value_track"/>',
                 '\t\t<image name="skyward_search_card" filename="skyward_search_card"/>',
                 '\t\t<image name="skyward_search_icon" filename="skyward_search_icon" retainaspect="1"/>',
                 '\t\t<image name="skyward_back" filename="skyward_back" retainaspect="1"/>',
                 '\t\t<image name="skyward_chevron" filename="skyward_chevron" retainaspect="1"/>',
                 '\t\t<image name="skyward_list_blank" filename="skyward_list_blank"/>',
                 '\t\t<image name="skyward_radio_true" filename="skyward_radio_true" retainaspect="1"/>',
                 '\t\t<image name="skyward_radio_false" filename="skyward_radio_false" retainaspect="1"/>',
                 '\t\t<image name="skyward_choice_true" filename="skyward_choice_true" retainaspect="1"/>',
                 '\t\t<image name="skyward_choice_false" filename="skyward_choice_false" retainaspect="1"/>',
                 '\t\t<image name="miuix_button_primary" filename="miuix_button_primary"/>',
                 '\t\t<image name="miuix_button_compact" filename="miuix_button_compact"/>',
                 '\t\t<image name="miuix_button_offset" filename="miuix_button_offset"/>',
                 '\t\t<image name="miuix_switch_true" filename="miuix_switch_true" retainaspect="1"/>',
                 '\t\t<image name="miuix_switch_false" filename="miuix_switch_false" retainaspect="1"/>',
                 '\t\t<image name="slider_danger" filename="slider_danger"/>',
                 '\t\t<image name="slider_danger_used" filename="slider_danger_used"/>',
                 '\t\t<image name="slider_danger_touch" filename="slider_danger_touch"/>']
    resources += [
        f'\t\t<image name="skyward_{name}" filename="skyward_{name}" retainaspect="1"/>'
        for name in (*ICON_NAMES, *ALIASES)
    ]
    xml = xml.replace(
        '\t\t<image name="main_button" filename="main_button"/>',
        '\t\t<image name="main_button" filename="main_button"/>\n' + "\n".join(resources),
        1,
    )
    xml = replace_variables(xml)
    header = '''\t\t\t<fill color="%accent_color%">
\t\t\t\t<placement x="0" y="0" w="%screen_width%" h="%header_height%"/>
\t\t\t</fill>
'''
    assert header in xml
    xml = xml.replace(header, "", 1)
    xml = xml.replace(
        '\t\t\t<fill color="%accent_color%">\n'
        '\t\t\t\t<placement x="0" y="row1_y" w="%screen_width%" h="tab_height"/>\n'
        '\t\t\t</fill>',
        "",
    )
    xml = re.sub(
        r'\t\t\t<image>\n\t\t\t\t<condition var1="tw_busy" var2="1"/>\n'
        r'\t\t\t\t<image resource="logo"/>.*?\t\t\t</image>\n\n'
        r'\t\t\t<button>\n\t\t\t\t<condition var1="tw_busy" var2="0"/>\n'
        r'\t\t\t\t<placement x="0" y="%status_height%"/>\n'
        r'\t\t\t\t<image resource="logo"/>.*?\t\t\t</button>\n',
        "",
        xml,
        count=1,
        flags=re.S,
    )
    assert '<image resource="logo"/>' not in xml
    page_match = template_block(xml, "page")
    page = page_match.group(0)
    navbar = re.search(
        r'\t\t\t<fill color="#000000">\n\t\t\t\t<condition var1="tw_busy" var2="0"/>\n'
        r'\t\t\t\t<placement x="0" y="%navbar_y%".*?(?=\t\t\t<action>\n\t\t\t\t<touch key="power"/>)',
        page,
        re.S,
    )
    assert navbar
    page = page[:navbar.start()] + page[navbar.end():]
    page = page.replace('<font resource="font_m"/>', '<font resource="font_status"/>')
    back = '''\t\t\t<button>
\t\t\t\t<condition var1="tw_busy" var2="0"/>
\t\t\t\t<fill color="#00000000"/>
\t\t\t\t<highlight color="%highlight_color%"/>
\t\t\t\t<placement x="0" y="110" w="180" h="150"/>
\t\t\t\t<action function="key">back</action>
\t\t\t</button>

\t\t\t<image>
\t\t\t\t<condition var1="tw_busy" var2="0"/>
\t\t\t\t<image resource="skyward_back"/>
\t\t\t\t<placement x="66" y="156"/>
\t\t\t</image>

'''
    anchor = '\t\t\t<action>\n\t\t\t\t<touch key="power"/>'
    assert anchor in page
    page = page.replace(anchor, back + anchor, 1)
    home = page.replace('name="page"', 'name="home"', 1).replace(back, "", 1)
    xml = xml[:page_match.start()] + home + "\n" + page + xml[page_match.end():]

    def console_template(name, card_resource, height):
        return f'''\t\t<template name="{name}">
\t\t\t<image>
\t\t\t\t<image resource="{card_resource}"/>
\t\t\t\t<placement x="36" y="400" w="1008" h="{height}"/>
\t\t\t</image>
\t\t\t<console>
\t\t\t\t<placement x="60" y="424" w="960" h="{height - 48}"/>
\t\t\t</console>
\t\t</template>
'''

    for name, card_resource, height in (
        ("console", "skyward_console_card", 1120),
        ("console_compact", "skyward_compact_console_card", 880),
    ):
        if f'<template name="{name}">' in xml:
            match = template_block(xml, name)
            xml = xml[:match.start()] + console_template(name, card_resource, height) + xml[match.end():]
        else:
            xml = xml.replace('\t\t<template name="console_terminal">',
                              console_template(name, card_resource, height) + '\n\t\t<template name="console_terminal">', 1)

    progress = template_block(xml, "progress_bar")
    progress_xml = progress.group(0).replace('x="%indent%" y="%row17a_y%"', 'x="36" y="1580"')
    xml = xml[:progress.start()] + progress_xml + xml[progress.end():]

    tabs = template_block(xml, "tabs_backup")
    tabs_xml = tabs.group(0)
    tabs_xml = re.sub(
        r'\t\t\t<fill color="%accent_color%">\n\t\t\t\t<placement x="0" y="row1_y" w="%screen_width%" h="tab_height"/>\n\t\t\t</fill>',
        '\t\t\t<image>\n\t\t\t\t<image resource="skyward_tab_card"/>\n'
        '\t\t\t\t<placement x="36" y="400" w="1008" h="116"/>\n\t\t\t</image>',
        tabs_xml,
    )
    tabs_xml = tabs_xml.replace('x="0" y="%row1_y%" w="%tab3_width%" h="%tab_height%"',
                                'x="36" y="410" w="336" h="96"')
    tabs_xml = tabs_xml.replace('x="%tab3_col2_x%" y="%row1_y%" w="%tab3_width%" h="%tab_height%"',
                                'x="372" y="410" w="336" h="96"')
    xml = xml[:tabs.start()] + tabs_xml + xml[tabs.end():]

    sort = template_block(xml, "sort_options")
    sort_xml = sort.group(0).replace('%row1a_y%', '420')
    xml = xml[:sort.start()] + sort_xml + xml[sort.end():]
    xml = xml.replace('<background color="#111111"/>', f'<background color="{BG}"/>')
    xml = xml.replace('<key-alphanumeric color="#111111"', f'<key-alphanumeric color="{CARD}"')
    xml = xml.replace('<key-other color="#111111"', f'<key-other color="{BUTTON}"')
    xml = xml.replace('color="#0090CA80"', f'color="{ACCENT}80"')
    xml = xml.replace('textcolor="#EEEEEE"', f'textcolor="{TEXT}"')
    xml = xml.replace('textcolor="#5b5b5bff"', f'textcolor="{SUBTITLE}FF"')
    return xml


def style_card_backgrounds(xml):
    start = xml.index('<style name="input">')
    end = xml.index("</style>", start)
    block = xml[start:end].replace("%background_color%", BUTTON)
    xml = xml[:start] + block + xml[end:]
    for style in ("console", "terminal"):
        start = xml.index(f'<style name="{style}">')
        end = xml.index("</style>", start)
        block = xml[start:end].replace("%background_color%", "%card_color%")
        xml = xml[:start] + block + xml[end:]
    for style in (
        "fileselector", "listbox", "scrolllist", "partitionlist", "partitionlist_storage",
        "advanced_listbox", "options_listbox",
    ):
        start = xml.index(f'<style name="{style}">')
        end = xml.index("</style>", start)
        block = xml[start:end].replace("%background_color%", "%transparent%")
        xml = xml[:start] + block + xml[end:]
    start = xml.index('<style name="main_button">')
    end = xml.index("</style>", start)
    block = xml[start:end].replace('<font resource="font_l"', '<font resource="font_m"')
    xml = xml[:start] + block + xml[end:]
    start = xml.index('<style name="slidervalue">')
    end = xml.index("</style>", start)
    block = xml[start:end].replace(
        '<resource handle="handle"/>',
        '<resource handle="handle" background="skyward_value_track"/>',
    ).replace('<colors line="%fileselector_linecolor%"/>', f'<colors line="{TRACK}" slider="%accent_color%"/>')
    block = block.replace('<font resource="font_m"', '<font resource="font_s"')
    xml = xml[:start] + block + xml[end:]
    xml = xml.replace(
        '<icon selected="handle" unselected="handle"/>',
        '<icon selected="skyward_list_blank" unselected="skyward_list_blank"/>',
    )
    xml = xml.replace(
        "\t</styles>",
        '''\t\t<style name="miuix_compact_button">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<image resource="miuix_button_compact"/>
\t\t\t<font resource="font_s" color="%text_button_color%"/>
\t\t</style>

\t\t<style name="miuix_offset_button">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<image resource="miuix_button_offset"/>
\t\t\t<font resource="font_s" color="%text_button_color%"/>
\t\t</style>

\t\t<style name="miuix_primary_button">
\t\t\t<highlight color="%caps_highlight_color%"/>
\t\t\t<image resource="miuix_button_primary"/>
\t\t\t<font resource="font_m" color="#FFFFFF"/>
\t\t</style>

\t\t<style name="settings_list">
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_m" spacing="12" color="%text_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t</style>

\t\t<style name="compact_listbox">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<icon selected="skyward_radio_true" unselected="skyward_radio_false"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_compact" spacing="0" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t</style>

\t\t<style name="choice_listbox">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<icon selected="skyward_choice_true" unselected="skyward_choice_false" placement="right"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_m" spacing="32" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t</style>

\t\t<style name="text_value">
\t\t\t<font resource="font_value" color="#6E6E73"/>
\t\t</style>

\t\t<style name="text_section">
\t\t\t<font resource="font_value" color="#7C7C82"/>
\t\t</style>

\t\t<style name="skyward_hit">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<fill color="#00000000"/>
\t\t</style>

\t\t<style name="slider_danger">
\t\t\t<placement x="%center_x%" y="%row23_y%"/>
\t\t\t<font resource="font_s" color="%text_fail_color%"/>
\t\t\t<resource base="slider_danger" used="slider_danger_used" touch="slider_danger_touch"/>
\t\t</style>
\t</styles>''',
        1,
    )
    return xml


def image(resource, x, y, w=None, h=None, conditions=""):
    size = f' w="{w}" h="{h}"' if w is not None else ""
    return f'''\t\t\t<image>
{conditions}\t\t\t\t<image resource="{resource}"/>
\t\t\t\t<placement x="{x}" y="{y}"{size}/>
\t\t\t</image>'''


TEXT_BOX_HEIGHTS = {"text_m": 70, "text_value": 57}


def text(value, x, y, style="text_m", placement=None, conditions=""):
    extra = f' placement="{placement}"' if placement is not None else ""
    return f'''\t\t\t<text style="{style}">
{conditions}\t\t\t\t<placement x="{x}" y="{y}"{extra}/>
\t\t\t\t<text>{value}</text>
\t\t\t</text>'''


def row_text(value, x, cy, style="text_m", placement=None, conditions=""):
    y = cy - TEXT_BOX_HEIGHTS[style] // 2
    return text(value, x, y, style, placement, conditions)


def hit(x, y, w, h, actions, conditions=""):
    return f'''\t\t\t<button style="skyward_hit">
{conditions}\t\t\t\t<placement x="{x}" y="{y}" w="{w}" h="{h}"/>
{actions}
\t\t\t</button>'''


def card_row(name, label, y, actions, h=125, conditions=""):
    return "\n\n".join((
        hit(36, y, 1008, h, actions, conditions),
        image(f"skyward_{name}", 84, y + (h - 84) // 2, conditions=conditions),
        row_text(label, 230, y + h // 2, conditions=conditions),
        image("skyward_chevron", 964, y + (h - 48) // 2, conditions=conditions),
    ))


def switch_row(label, y, variable, off_value, on_value):
    enabled = f'\t\t\t\t<condition var1="{variable}" op="!=" var2="0"/>\n'
    disabled = f'\t\t\t\t<condition var1="{variable}" var2="0"/>\n'
    return "\n\n".join((
        hit(36, y, 1008, 100, f'\t\t\t\t<action function="set">{variable}={off_value}</action>', enabled),
        hit(36, y, 1008, 100, f'\t\t\t\t<action function="set">{variable}={on_value}</action>', disabled),
        row_text(label, 96, y + 50),
        image("miuix_switch_true", 857, y + 8, conditions=enabled),
        image("miuix_switch_false", 857, y + 8, conditions=disabled),
    ))


def button_data(button):
    label = re.search(r"<text>(.*?)</text>", button, re.S).group(1)
    actions = re.search(r"\t\t\t\t<action(?:s)?(?:\s|>).*", button, re.S).group(0)
    actions = actions.rsplit("\t\t\t</button>", 1)[0].rstrip()
    blocks = re.findall(
        r"\t\t\t\t<conditions>.*?\t\t\t\t</conditions>|\t\t\t\t<condition[^>]+/>",
        button,
        re.S,
    )
    conditions = "\n".join(blocks) + "\n" if blocks else ""
    return label, actions, conditions


def page_block(xml, name):
    start = xml.index(f'\t\t<page name="{name}">')
    end = xml.index("\t\t</page>", start) + len("\t\t</page>")
    return start, end, xml[start:end]


def make_main_page(xml):
    start = xml.index('\t\t<page name="main2">')
    end = xml.index("\t\t</page>", start)
    original = xml[start:end]
    buttons = re.findall(r"\t\t\t<button style=\"main_button\">.*?\t\t\t</button>", original, re.S)
    assert len(buttons) == 8
    by_key = {}
    for button in buttons:
        match = re.search(r"\{@([a-z_]+?)(?:=[^}]*)?\}", button)
        assert match
        key = match.group(1).replace("_btn", "")
        label = re.search(r"<text>(.*?)</text>", button, re.S).group(1)
        actions = re.search(r"\t\t\t\t<action(?:s)?(?:\s|>).*", button, re.S).group(0)
        actions = actions.rsplit("\t\t\t</button>", 1)[0].rstrip()
        by_key[key] = (label, actions)

    parts = [
        '\t\t<page name="main2">',
        '\t\t\t<template name="home"/>',
        '\t\t\t<action>\n\t\t\t\t<action function="wlancheck"></action>\n\t\t\t</action>',
        text("Skyward", 78, 200, "text_l"),
        image("skyward_search_card", 36, 310, 1008, 96),
        hit(36, 310, 1008, 96, '\t\t\t\t<action function="page">skyward_search</action>'),
        image("skyward_search_icon", 64, 334),
        text("搜索功能与分区", 140, 333, "text_value"),
        image("skyward_list_card", 36, 440, 1008, 160),
        hit(36, 440, 1008, 160, '\t\t\t\t<action function="page">skyward_about</action>'),
        image("skyward_phone", 84, 478),
        text("%tw_device_model%", 230, 465),
        text("%tw_device_codename% · %tw_version%", 230, 525, "text_value"),
        image("skyward_chevron", 964, 496),
        image("skyward_list_card", 36, 630, 1008, 110),
        hit(36, 630, 1008, 110, '\t\t\t\t<action function="page">wlan</action>'),
        image("skyward_wlan", 84, 643),
        row_text("{@wlan=WLAN}", 230, 685),
        row_text("已连接", 920, 685, "text_value", 1, '\t\t\t\t<condition var1="tw_wlan_connected" var2="1"/>\n'),
        row_text("未连接", 920, 685, "text_value", 1, '\t\t\t\t<condition var1="tw_wlan_connected" var2="0"/>\n'),
        image("skyward_chevron", 964, 661),
        image("skyward_list_card", 36, 770, 1008, 440),
    ]
    for index, key in enumerate(("install", "backup", "restore", "mount")):
        label, actions = by_key[key]
        parts.append(card_row(key, label, 770 + index * 110, actions, h=110))
    parts.append(image("skyward_list_card", 36, 1240, 1008, 440))
    for index, key in enumerate(("wipe", "advanced", "settings", "reboot")):
        label, actions = by_key[key]
        parts.append(card_row(key, label, 1240 + index * 110, actions, h=110))
    xml = xml[:start] + "\n\n".join(parts) + "\n" + xml[end:]
    return make_search_page(xml)


def make_search_page(xml):
    entries = (
        ("install", "安装", '<actions><action function="queueclear"/><action function="page">install</action></actions>'),
        ("backup", "备份", '<action function="page">backup</action>'),
        ("restore", "恢复", '<action function="page">restore</action>'),
        ("mount", "挂载", '<action function="page">mount</action>'),
        ("wipe", "清除数据", '<action function="page">wipe</action>'),
        ("advanced", "高级", '<action function="page">advanced</action>'),
        ("settings", "设置", '<action function="page">settings</action>'),
        ("reboot", "重启", '<action function="page">reboot</action>'),
        ("wlan", "WLAN 与网络", '<action function="page">wlan</action>'),
        ("terminal", "终端", '<action function="page">terminalcommand</action>'),
        ("files", "文件管理", '<action function="page">filemanagerlist</action>'),
        ("theme", "主题中心", '<action function="page">theme_center</action>'),
        ("extension", "扩展功能", '<action function="page">extension</action>'),
        ("display", "显示与交互", '<action function="page">settings_display</action>'),
        ("language", "语言", '<action function="page">settings_language</action>'),
        ("timezone", "时区", '<action function="page">settings_timezone</action>'),
    )
    items = []
    for key, label, action in entries:
        items.append(f'''\t\t\t\t<listitem name="{label}">
\t\t\t\t\t<condition var1="tw_skyward_search_done" var2="1"/>
\t\t\t\t\t<condition var1="tw_search_{key}" var2="1"/>
\t\t\t\t\t{action}
\t\t\t\t</listitem>''')
    quick_buttons = []
    for index, (keyword, query) in enumerate((("备份", "备份"), ("刷机", "刷机"), ("时区", "时区"), ("设置", "设置"))):
        quick_buttons.append(f'''\t\t\t<button style="miuix_offset_button">
\t\t\t\t<placement x="{36 + index * 252}" y="520" w="234" h="80"/>
\t\t\t\t<text>{keyword}</text>
\t\t\t\t<actions>
\t\t\t\t\t<action function="set">tw_skyward_search={query}</action>
\t\t\t\t\t<action function="skywardsearch"/>
\t\t\t\t</actions>
\t\t\t</button>''')
    page = f'''\t\t<page name="skyward_search">
\t\t\t<template name="page"/>
\t\t\t<action>
\t\t\t\t<actions>
\t\t\t\t\t<action function="set">tw_skyward_search=</action>
\t\t\t\t\t<action function="set">tw_skyward_search_done=0</action>
\t\t\t\t\t<action function="set">tw_skyward_search_count=0</action>
\t\t\t\t</actions>
\t\t\t</action>
{text("搜索", 78, 200, "text_l")}
{image("skyward_search_card", 36, 320, 1008, 110)}
\t\t\t<input>
\t\t\t\t<placement x="72" y="335" w="936" h="80"/>
\t\t\t\t<text>%tw_skyward_search%</text>
\t\t\t\t<data name="tw_skyward_search"/>
\t\t\t\t<action function="skywardsearch"/>
\t\t\t</input>
{text("输入拼音或英文按回车，也可点击中文快捷词", 86, 470, "text_value")}
{chr(10).join(quick_buttons)}
\t\t\t<listbox style="options_listbox">
\t\t\t\t<placement x="36" y="660" w="1008" h="430"/>
{chr(10).join(items)}
\t\t\t</listbox>
\t\t\t<text style="text_m">
\t\t\t\t<condition var1="tw_skyward_search_done" var2="1"/>
\t\t\t\t<condition var1="tw_skyward_search_count" var2="0"/>
\t\t\t\t<placement x="86" y="690"/>
\t\t\t\t<text>没有找到匹配功能</text>
\t\t\t</text>
\t\t\t<template name="keyboardtemplate"/>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t</page>

'''
    return xml.replace('\t\t<page name="main2">', page + '\t\t<page name="main2">', 1)


def replace_page(xml, name, page):
    start, end, _ = page_block(xml, name)
    return xml[:start] + page + xml[end:]


def make_settings_overview(xml):
    _, _, page = page_block(xml, "settings")
    listbox_match = re.search(r'\t\t\t<listbox style="scrolllist">.*?\t\t\t</listbox>', page, re.S)
    assert listbox_match
    items = re.findall(r'\t\t\t\t<listitem .*?\t\t\t\t</listitem>', listbox_match.group(0), re.S)
    by_key = {}
    for item in items:
        match = re.search(r'<listitem name="\{@([^=]+)=', item)
        assert match
        by_key[match.group(1)] = item
    groups = {
        "settings_general": (
            "通用设置",
            ("use24clock_chk", "rev_navbar_chk", "simact_chk", "simfail_chk", "sha2_chk"),
        ),
        "settings_install": (
            "安装与刷机",
            ("auto_disable_avb2", "zip_sig_chk", "install_reboot_chk", "use_rmrf_chk",
             "skip_digest_zip_chk", "unmount_sys_install", "auto_reflashtwrp_chk"),
        ),
        "settings_backup": (
            "备份与校验",
            ("disable_backup_space_chk", "skip_digest_backup_chk", "restore_enable_digest_chk"),
        ),
    }
    used = [key for _, (_, keys) in groups.items() for key in keys]
    assert len(used) == len(by_key) and set(used) == set(by_key), (set(by_key) - set(used), set(used) - set(by_key))
    restore = re.search(r'\t\t\t<button style="main_button_half_height">.*?\t\t\t</button>', page, re.S)
    assert restore
    parts = [
        '\t\t<page name="settings">',
        '\t\t\t<template name="page"/>',
        text("设置", 78, 240, "text_l"),
        text("通用", 86, 340, "text_section"),
        image("skyward_list_card", 36, 400, 1008, 375),
    ]
    for index, (label, icon, target) in enumerate((
        ("通用设置", "gear", "settings_general"),
        ("安装与刷机", "install", "settings_install"),
        ("备份与校验", "backup", "settings_backup"),
    )):
        parts.append(card_row(icon, label, 400 + index * 125,
                              f'\t\t\t\t<action function="page">{target}</action>'))
    parts.extend((text("个性化", 86, 820, "text_section"),
                  image("skyward_list_card", 36, 870, 1008, 125),
                  card_row("phone", "显示与交互", 870,
                           '\t\t\t\t<action function="page">settings_display</action>'),
                  restore.group(0),
                  '\t\t\t<action>\n\t\t\t\t<touch key="home"/>\n\t\t\t\t<action function="page">main</action>\n\t\t\t</action>',
                  '\t\t\t<action>\n\t\t\t\t<touch key="back"/>\n\t\t\t\t<action function="page">main</action>\n\t\t\t</action>',
                  '\t\t</page>'))
    xml = replace_page(xml, "settings", "\n\n".join(parts))
    subpages = []
    for name, (title, keys) in groups.items():
        height = len(keys) * 100 + 20
        content = "\n".join(by_key[key] for key in keys)
        subpages.append(f'''\t\t<page name="{name}">
\t\t\t<template name="page"/>
{text("设置", 78, 240, "text_l")}
{text(title, 86, 345, "text_value")}
\t\t\t<listbox style="settings_list">
\t\t\t\t<placement x="36" y="400" w="1008" h="{height}"/>
\t\t\t\t<icon selected="miuix_switch_true" unselected="miuix_switch_false" placement="right"/>
{content}
\t\t\t</listbox>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">settings</action>
\t\t\t</action>
\t\t</page>

''')
    anchor = '\t\t<page name="settings">'
    xml = xml.replace(anchor, "".join(subpages) + anchor, 1)
    return make_display_pages(xml)


def make_display_pages(xml):
    _, _, screen = page_block(xml, "settings_screen")
    _, _, vibration = page_block(xml, "settings_vibration")
    brightness = next(node for node in re.findall(r'\t\t\t<slidervalue>.*?\t\t\t</slidervalue>', screen, re.S)
                      if 'tw_brightness_pct' in node)
    strength = next(node for node in re.findall(r'\t\t\t<slidervalue>.*?\t\t\t</slidervalue>', vibration, re.S)
                    if 'tw_button_vibrate' in node)
    brightness = re.sub(r'<placement[^>]+/>', '<placement x="72" y="440" w="936"/>', brightness, count=1)
    strength = re.sub(r'<placement[^>]+/>', '<placement x="72" y="960" w="936"/>', strength, count=1)
    brightness = brightness.replace('{@screen_bright_slider=Brightness: %tw_brightness_pct%%}', '屏幕亮度：%tw_brightness_pct%%')
    strength = strength.replace('{@button_vibration=Button Vibration:}', '振动强度')

    timeout_values = []
    for seconds, label in ((0, "永不"), (15, "15 秒"), (30, "30 秒"), (60, "1 分钟"),
                           (120, "2 分钟"), (300, "5 分钟"), (600, "10 分钟")):
        condition = f'\t\t\t\t<condition var1="tw_screen_timeout_secs" var2="{seconds}"/>\n'
        timeout_values.append(row_text(label, 920, 712, "text_value", 1, condition))
    display = f'''\t\t<page name="settings_display">
\t\t\t<template name="page"/>
{text("显示与交互", 78, 240, "text_l")}
{text("显示", 86, 340, "text_section")}
{image("skyward_list_card", 36, 400, 1008, 420)}
{brightness}
{hit(36, 650, 1008, 125, chr(9) * 4 + '<action function="page">settings_timeout</action>')}
{row_text("息屏时间", 96, 712)}
{chr(10).join(timeout_values)}
{image("skyward_chevron", 964, 688)}
{text("振动", 86, 860, "text_section")}
{image("skyward_list_card", 36, 920, 1008, 380)}
{strength}
{switch_row("触摸振动", 1160, "tw_button_vibrate", 0, 60)}
{text("通用", 86, 1340, "text_section")}
{image("skyward_list_card", 36, 1400, 1008, 250)}
{card_row("globe", "语言", 1400, chr(9) * 4 + '<action function="page">settings_language</action>')}
{card_row("clock", "时区", 1525, chr(9) * 4 + '<action function="page">settings_timezone</action>')}
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">settings</action>
\t\t\t</action>
\t\t</page>

'''
    timeout_choices = []
    for seconds, label in ((15, "15 秒"), (30, "30 秒"), (60, "1 分钟"),
                           (120, "2 分钟"), (300, "5 分钟"), (600, "10 分钟"), (0, "永不")):
        timeout_choices.append(f'''\t\t\t\t<listitem name="{label}">{seconds}
\t\t\t\t\t<actions>
\t\t\t\t\t\t<action function="set">tw_screen_timeout_secs={seconds}</action>
\t\t\t\t\t\t<action function="page">settings_display</action>
\t\t\t\t\t</actions>
\t\t\t\t</listitem>''')
    timeout_page = f'''\t\t<page name="settings_timeout">
\t\t\t<template name="page"/>
{text("息屏时间", 78, 240, "text_l")}
\t\t\t<listbox style="choice_listbox">
\t\t\t\t<placement x="36" y="400" w="1008" h="700"/>
\t\t\t\t<data name="tw_screen_timeout_secs"/>
{chr(10).join(timeout_choices)}
\t\t\t</listbox>
{text("无操作达到所选时间后自动关闭屏幕。", 86, 1160, "text_value")}
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">settings_display</action>
\t\t\t</action>
\t\t</page>

'''
    xml = xml.replace('\t\t<page name="settings">', display + timeout_page + '\t\t<page name="settings">', 1)

    zones = (
        ("中国标准时间", "北京、上海", "TAIST-8;CN", 0),
        ("香港时间", "香港", "TAIST-8;HK", 0),
        ("台北时间", "台北", "TAIST-8;TW", 0),
        ("日本标准时间", "东京", "JST-9;JST", 0),
        ("协调世界时", "UTC", "UTC0;UTC", 0),
        ("英国时间", "伦敦", "GMT0;BST,M3.5.0,M10.5.0", 1),
        ("中欧时间", "柏林、巴黎", "CET-1;CEST,M3.5.0,M10.5.0", 1),
        ("美国东部时间", "纽约", "EST5;EDT,M3.2.0,M11.1.0", 1),
        ("美国太平洋时间", "洛杉矶", "PST8;PDT,M3.2.0,M11.1.0", 1),
    )
    zone_rows = []
    for label, cities, zone, dst in zones:
        zone_rows.append(f'''\t\t\t\t<listitem name="{label} · {cities}">{zone}
\t\t\t\t\t<actions>
\t\t\t\t\t\t<action function="set">tw_time_zone_guioffset=0</action>
\t\t\t\t\t\t<action function="set">tw_time_zone_guidst={dst}</action>
\t\t\t\t\t\t<action function="setguitimezone"/>
\t\t\t\t\t</actions>
\t\t\t\t</listitem>''')
    timezone_page = f'''\t\t<page name="settings_timezone">
\t\t\t<template name="page"/>
\t\t\t<action>
\t\t\t\t<condition var1="tw_time_zone_guisel" var2="TAIST-8;TAIDT"/>
\t\t\t\t<action function="set">tw_time_zone_guisel=TAIST-8;CN</action>
\t\t\t</action>
{text("时区", 78, 240, "text_l")}
\t\t\t<listbox style="choice_listbox">
\t\t\t\t<placement x="36" y="400" w="1008" h="850"/>
\t\t\t\t<data name="tw_time_zone_guisel"/>
{chr(10).join(zone_rows)}
\t\t\t</listbox>
{text("状态栏和各页面中的时间按所选时区显示。", 86, 1310, "text_value")}
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">settings_display</action>
\t\t\t</action>
\t\t</page>'''
    return replace_page(xml, "settings_timezone", timezone_page)


def make_wlan_pages(xml):
    page = '''\t\t<page name="select_wlan">
\t\t\t<template name="page"/>
\t\t\t<text style="text_l">
\t\t\t\t<placement x="78" y="240"/>
\t\t\t\t<text>选择网络</text>
\t\t\t</text>
\t\t\t<text style="text_value">
\t\t\t\t<placement x="86" y="345"/>
\t\t\t\t<text>选择要连接的 WLAN 网络</text>
\t\t\t</text>
\t\t\t<wlanlist style="choice_listbox">
\t\t\t\t<placement x="36" y="400" w="1008" h="1000"/>
\t\t\t\t<data name="tw_selected_wlan"/>
\t\t\t</wlanlist>
\t\t\t<button style="miuix_primary_button">
\t\t\t\t<placement x="36" y="1460" w="1008" h="120"/>
\t\t\t\t<text>{@next_btn=Next}</text>
\t\t\t\t<actions>
\t\t\t\t\t<action function="set">tw_back=wlan</action>
\t\t\t\t\t<action function="overlay"/>
\t\t\t\t\t<action function="page">wlan_password</action>
\t\t\t\t</actions>
\t\t\t</button>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="overlay"/>
\t\t\t</action>
\t\t</page>'''
    return replace_page(xml, "select_wlan", page)


def make_advanced_page(xml):
    _, _, page = page_block(xml, "advanced")
    more_match = re.search(r'\t\t\t<listbox style="advanced_listbox">.*?\t\t\t</listbox>', page, re.S)
    assert more_match
    more_list = more_match.group(0)
    page = page.replace(more_list, "", 1)
    buttons = re.findall(
        r'\t\t\t<button style="main_button(?:_half_height)?">.*?\t\t\t</button>',
        page,
        re.S,
    )
    targets = ("copylog", "sideload", "terminalcommand", "filemanagerlist", "wlan", "extension")
    icons = ("log", "usb", "terminal", "folder", "wlan", "layers")
    by_target = {target: [] for target in targets}
    for button in buttons:
        match = re.search(r'<action function="page">([^<]+)</action>', button)
        assert match and match.group(1) in by_target
        by_target[match.group(1)].append(button)
    assert all(by_target.values())
    page = re.sub(
        r'\n?\t\t\t<button style="main_button(?:_half_height)?">.*?\t\t\t</button>\n?',
        "\n",
        page,
        flags=re.S,
    )
    parts = [text("常用工具", 86, 360, "text_section"), image("skyward_list_card", 36, 400, 1008, 875)]
    for index, (target, icon) in enumerate(zip(targets, icons)):
        for button in by_target[target]:
            label, actions, conditions = button_data(button)
            parts.append(card_row(icon, label, 400 + index * 125, actions, conditions=conditions))
    parts.append(card_row("more", "更多功能", 1150,
                          '\t\t\t\t<action function="page">advanced_more</action>'))
    title_end = page.index("\t\t\t</text>") + len("\t\t\t</text>")
    page = page[:title_end] + "\n\n" + "\n\n".join(parts) + page[title_end:]
    xml = replace_page(xml, "advanced", page)
    more_list = re.sub(r'<placement[^>]+/>', '<placement x="36" y="400" w="1008" h="1000"/>', more_list, count=1)
    more_page = f'''\t\t<page name="advanced_more">
\t\t\t<template name="page"/>
{text("更多功能", 78, 240, "text_l")}
{text("高级工具与系统选项", 86, 345, "text_value")}
{more_list}
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">advanced</action>
\t\t\t</action>
\t\t</page>

'''
    return xml.replace('\t\t<page name="advanced">', more_page + '\t\t<page name="advanced">', 1)


def make_reboot_pages(xml):
    _, _, page = page_block(xml, "reboot")
    items = re.findall(r'\t\t\t\t<listitem .*?\t\t\t\t</listitem>', page, re.S)
    by_key = {}
    for item in items:
        key = re.search(r'\{@([^=]+)=', item).group(1)
        by_key[key] = item
    slot_text = re.search(r'\t\t\t<text style="text_m">.*?current_boot_slot.*?\t\t\t</text>', page, re.S).group(0)
    slot_text = slot_text.replace('style="text_m"', 'style="text_value"', 1)
    slot_text = re.sub(r'<placement[^>]+/>', '<placement x="86" y="560"/>', slot_text, count=1)
    slot_buttons = re.findall(r'\t\t\t<button style="main_button">.*?\t\t\t</button>', page, re.S)
    assert len(slot_buttons) == 2
    for index, button in enumerate(slot_buttons):
        updated = button.replace('style="main_button"', 'style="main_button_half_height"', 1)
        updated = re.sub(r'<placement[^>]+/>', f'<placement x="{36 if index == 0 else 552}" y="700" w="492" h="120"/>', updated, count=1)
        slot_buttons[index] = updated
    navigation = '''\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>'''

    def tabs(active):
        parts = [image("skyward_tab_card", 36, 340, 1008, 116)]
        for index, (label, target) in enumerate((("重启", "reboot"), ("关机", "reboot_poweroff"), ("槽位", "reboot_slots"))):
            parts.append(f'''\t\t\t<button style="tab">
\t\t\t\t<placement x="{36 + index * 336}" y="350" w="336" h="96"/>
\t\t\t\t<text>{label}</text>
\t\t\t\t<action function="page">{target}</action>
\t\t\t</button>''')
        parts.append(f'\t\t\t<fill color="%accent_color%">\n\t\t\t\t<placement x="{76 + active * 336}" y="438" w="256" h="4"/>\n\t\t\t</fill>')
        return "\n\n".join(parts)

    reboot_items = "\n".join(by_key[key] for key in (
        "rb_system_btn", "rb_recovery_btn", "rb_bootloader_btn",
        "rb_download_btn", "fastboot_button", "rb_edl_btn",
    ))
    reboot_page = f'''\t\t<page name="reboot">
\t\t\t<template name="page"/>
{text("重启", 78, 240, "text_l")}
{tabs(0)}
\t\t\t<listbox style="advanced_listbox">
\t\t\t\t<placement x="36" y="520" w="1008" h="800"/>
{reboot_items}
\t\t\t</listbox>
{navigation}
\t\t</page>

'''
    poweroff_page = f'''\t\t<page name="reboot_poweroff">
\t\t\t<template name="page"/>
{text("关机", 78, 240, "text_l")}
{tabs(1)}
\t\t\t<listbox style="advanced_listbox">
\t\t\t\t<placement x="36" y="520" w="1008" h="250"/>
{by_key["rb_poweroff_btn"]}
\t\t\t</listbox>
{text("设备将关闭电源，请确认当前没有正在执行的操作。", 86, 830, "text_value")}
{navigation}
\t\t</page>

'''
    slots_page = f'''\t\t<page name="reboot_slots">
\t\t\t<template name="page"/>
{text("槽位", 78, 240, "text_l")}
{tabs(2)}
{slot_text}
{chr(10).join(slot_buttons)}
{navigation}
\t\t</page>

'''
    anchor = '\t\t<page name="reboot">'
    xml = xml.replace(anchor, poweroff_page + slots_page + anchor, 1)
    return replace_page(xml, "reboot", reboot_page)


def make_theme_center_page(xml):
    _, _, page = page_block(xml, "theme_center")
    buttons = re.findall(
        r'\t\t\t<button style="main_button_half_height_full_width">.*?\t\t\t</button>',
        page,
        re.S,
    )
    assert len(buttons) == 3
    first = page.index(buttons[0])
    page = page.replace("".join(buttons), "")
    for button in buttons:
        page = page.replace(button, "")
    parts = []
    for index, (button, icon) in enumerate(zip(buttons, ("gear", "phone", "install"))):
        label, actions, conditions = button_data(button)
        y = 400 + index * 144
        parts.append(image("skyward_list_card", 36, y, 1008, 120))
        parts.append(card_row(icon, label, y, actions, h=120, conditions=conditions))
    page = page[:first] + "\n\n".join(parts) + "\n" + page[first:]
    return replace_page(xml, "theme_center", page)


def make_wipe_page(xml):
    _, _, page = page_block(xml, "wipe")
    buttons = re.findall(
        r'\t\t\t<button style="main_button_half_height">.*?\t\t\t</button>',
        page,
        re.S,
    )
    assert len(buttons) == 3
    page = re.sub(
        r'\n?\t\t\t<button style="main_button_half_height">.*?\t\t\t</button>\n?',
        "\n",
        page,
        flags=re.S,
    )

    def translated(name):
        match = re.search(rf'<text>(\{{@{name}=[^}}]+\}})</text>', page)
        assert match, name
        return match.group(1)

    labels = {
        name: translated(name)
        for name in ("factory_reset_hdr", "factory_reset1", "factory_reset2")
    }
    page = re.sub(
        r'\n?\t\t\t<text style="[^"]+">.*?\t\t\t</text>\n?',
        lambda match: "\n" + match.group(0) if "{@wipe_hdr=" in match.group(0) else "\n",
        page,
        flags=re.S,
    )
    parts = [
        text(labels["factory_reset_hdr"], 86, 340),
        text(labels["factory_reset1"], 86, 420, "text_value"),
        text(labels["factory_reset2"], 86, 480, "text_value"),
        text("此操作无法撤销，请提前备份重要数据。", 86, 560, "text_value"),
        text("更多清除方式", 86, 650, "text_section"),
        image("skyward_list_card", 36, 700, 1008, 250),
    ]
    for index, group in enumerate((buttons[:1], buttons[1:])):
        for button in group:
            label, actions, conditions = button_data(button)
            parts.append(card_row("wipe", label, 700 + index * 125, actions, conditions=conditions))
    title_end = page.index("\t\t\t</text>") + len("\t\t\t</text>")
    page = page[:title_end] + "\n\n" + "\n\n".join(parts) + page[title_end:]
    page = page.replace("\t\t\t<slider>", '\t\t\t<slider style="slider_danger">', 1)
    return replace_page(xml, "wipe", page)


def make_confirm_page(xml):
    _, _, page = page_block(xml, "confirm_action")
    replacements = {
        '<placement x="%center_x%" y="%row2_y%" placement="5"/>': '<placement x="86" y="480"/>',
        '<placement x="%center_x%" y="%row3_y%" placement="5"/>': '<placement x="86" y="540"/>',
        '<placement x="%center_x%" y="%row4_y%" placement="5"/>': '<placement x="86" y="600"/>',
        '<placement x="%center_x%" y="%row5_y%" placement="5"/>': '<placement x="86" y="660"/>',
        '<placement x="%center_x%" y="%row7_y%" placement="5"/>': '<placement x="86" y="780"/>',
    }
    for old, new in replacements.items():
        assert old in page
        page = page.replace(old, new, 1)
    title_end = page.index("\t\t\t</text>") + len("\t\t\t</text>")
    card = image("skyward_list_card", 36, 400, 1008, 440)
    page = page[:title_end] + "\n\n" + card + page[title_end:]
    return replace_page(xml, "confirm_action", page)


def add_about_page(xml):
    if '<page name="skyward_about">' in xml:
        return xml
    page = f'''\t\t<page name="skyward_about">
\t\t\t<template name="page"/>
{text("Skyward", 78, 240, "text_l")}
{image("skyward_list_card", 36, 400, 1008, 360)}
{text("%tw_device_model%", 96, 490)}
{text("设备代号", 96, 590, "text_value")}
{text("%tw_device_codename%", 980, 590, "text_value", 1)}
{text("TWRP 版本", 96, 680, "text_value")}
{text("%tw_version%", 980, 680, "text_value", 1)}
{text("界面与图标", 96, 850, "text_value")}
{text("kirklin / Skyward", 96, 920)}
{text("TWRP 功能由 TeamWin 与设备树补丁提供", 96, 990, "text_value")}
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main2</action>
\t\t\t</action>
\t\t</page>

'''
    anchor = '\t\t<page name="advanced">'
    assert anchor in xml
    return xml.replace(anchor, page + anchor, 1)


def add_card_backgrounds(xml):
    pattern = re.compile(
        r'(?P<indent>\t+)<(?P<tag>listbox|fileselector|partitionlist|scrolllist|wlanlist)(?P<attrs>[^>]*)>\n'
        r'(?P<placement>\t+<placement[^>]+/>)'
    )

    def add(match):
        indent = match.group("indent")
        placement = match.group("placement")
        return (f'{indent}<image>\n{indent}\t<image resource="skyward_list_card"/>\n'
                f'{placement}\n{indent}</image>\n{match.group(0)}')

    return pattern.sub(add, xml)


def action_icon(label, actions):
    value = (label + " " + actions).lower()
    for words, icon in (
        (("reboot", "poweroff", "shutdown", "重启", "关机"), "power"),
        (("backup", "备份"), "backup"),
        (("restore", "恢复"), "restore"),
        (("delete", "wipe", "format", "清除", "删除", "格式化"), "wipe"),
        (("mount", "挂载"), "mount"),
        (("terminal", "edit", "chmod", "rename", "终端", "编辑"), "terminal"),
        (("language", "语言"), "globe"),
        (("timezone", "time zone", "时区"), "clock"),
        (("sideload", "usb", "mtp"), "usb"),
        (("storage", "folder", "file", "copy", "move", "存储", "文件", "复制", "移动"), "folder"),
        (("setting", "设置"), "gear"),
        (("slot", "system", "系统", "槽位"), "layers"),
        (("lock", "decrypt", "encrypt", "密码", "解密", "加密"), "lock"),
        (("log", "日志"), "log"),
    ):
        if any(word in value for word in words):
            return icon
    return "layers"


def make_action_list_page(xml, name, start_y):
    _, _, page = page_block(xml, name)
    buttons = re.findall(r'\t\t\t<button style="[^"]*main_button[^"]*">.*?\t\t\t</button>', page, re.S)
    assert buttons, name
    first = page.index(buttons[0])
    for button in buttons:
        page = page.replace(button, "", 1)
    ordered = []
    seen = set()
    for button in buttons:
        placement = re.search(r'\t\t\t\t<placement[^>]+/>', button).group(0)
        if placement not in seen:
            seen.add(placement)
            ordered.append(placement)
    height = len(ordered) * 125
    parts = [image("skyward_list_card", 36, start_y, 1008, height)]
    for row_index, placement in enumerate(ordered):
        group = [b for b in buttons if re.search(r'\t\t\t\t<placement[^>]+/>', b).group(0) == placement]
        for button in group:
            label, actions, conditions = button_data(button)
            icon = action_icon(label, actions)
            parts.append(card_row(icon, label, start_y + row_index * 125, actions, conditions=conditions))
    page = page[:first] + "\n\n".join(parts) + "\n" + page[first:]
    return replace_page(xml, name, page)


def refine_remaining_pages(xml):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)
    pages = {page.attrib["name"]: page for page in root.findall(".//page")}

    def placement(node):
        found = node.find("placement")
        if found is None:
            found = ET.SubElement(node, "placement")
        return found

    def place(node, x, y, w=None, h=None, align=None):
        p = placement(node)
        p.attrib.clear()
        p.set("x", str(x))
        p.set("y", str(y))
        if w is not None:
            p.set("w", str(w))
        if h is not None:
            p.set("h", str(h))
        if align is not None:
            p.set("placement", str(align))

    def direct(page, tag):
        return [node for node in page if node.tag == tag]

    def action_buttons(page):
        return [node for node in direct(page, "button") if "main_button" in node.attrib.get("style", "")]

    def button_grid(page, y, full=False):
        buttons = action_buttons(page)
        positions = []
        for button in buttons:
            p = placement(button)
            key = (p.get("x"), p.get("y"))
            if key not in positions:
                positions.append(key)
        for index, key in enumerate(positions):
            group = [b for b in buttons if (placement(b).get("x"), placement(b).get("y")) == key]
            for button in group:
                if full:
                    label = (button.findtext("text") or "").lower()
                    primary = any(word in label for word in (
                        "开始", "确定", "设置语言", "设置时区", "连接", "刷入", "安装",
                        "ok_btn", "set ", "apply", "confirm", "connect",
                    ))
                    button.set("style", "miuix_primary_button" if primary else "main_button_half_height_full_width")
                    place(button, 36, y + index * 140, 1008, 120)
                else:
                    button.set("style", "main_button_half_height")
                    x = 36 if key[0] in ("%indent%", "indent", "36") else 552
                    place(button, x, y + (index // 2) * 140, 492, 120)

    def add_card(page, before, y, h):
        card = ET.Element("image")
        ET.SubElement(card, "image", {"resource": "skyward_list_card"})
        ET.SubElement(card, "placement", {"x": "36", "y": str(y), "w": "1008", "h": str(h)})
        page.insert(list(page).index(before), card)
        return card

    headers = set()
    for page in pages.values():
        titles = [node for node in direct(page, "text") if node.attrib.get("style") == "text_l"]
        for title in titles:
            place(title, 78, 200 if page.attrib["name"] in ("main2", "skyward_search") else 240)
            headers.add(title)
        for node in direct(page, "text"):
            p = node.find("placement")
            if p is not None and p.get("y") == "%row4_header_y%":
                if node.attrib.get("style") == "text_m":
                    node.set("style", "text_value")
                place(node, 86, 345)
                headers.add(node)

    for name in ("settings_screen", "settings_vibration", "settings_language", "settings_timezone"):
        page = pages[name]
        for node in list(page):
            if node.tag == "template" and node.attrib.get("name") == "tabs_settings":
                page.remove(node)
            elif node.tag == "fill" and node.find("placement") is not None \
                    and node.find("placement").get("y") == "%row_tab_y%":
                page.remove(node)
        for action in direct(page, "action"):
            touch = action.find("touch")
            target = action.find("action")
            if touch is not None and touch.attrib.get("key") == "back" and target is not None:
                target.text = "settings_display" if name in ("settings_language", "settings_timezone") else "settings"

    page = pages["settings_screen"]
    timeout_buttons = [node for node in direct(page, "button")
                       if "enable_timeout_chk" in (node.findtext("text") or "")]
    for button in timeout_buttons:
        place(button, 72, 415, 936, 100)
    if timeout_buttons:
        add_card(page, timeout_buttons[0], 400, 130)

    page = pages["flash_confirm"]
    flash_texts = [node for node in direct(page, "text") if node not in headers]
    text_positions = (430, 490, 550, 640, 700, 770, 830)
    for node, y in zip(flash_texts, text_positions):
        if "warn" in (node.findtext("text") or ""):
            node.set("style", "text_value")
        place(node, 86, y)
    if flash_texts:
        add_card(page, flash_texts[0], 400, 540)
    place(direct(page, "listbox")[0], 36, 980, 1008, 320)
    button_grid(page, 1350)

    for name in (
        "install", "restore", "restore_force", "ota_extract", "repackselect",
        "filemanagerlist", "choosedestinationfolder",
    ):
        page = pages[name]
        selector = direct(page, "fileselector")[0]
        has_sort = any(node.attrib.get("name") == "sort_options" for node in direct(page, "template"))
        selector_y = 580 if has_sort else 400
        place(selector, 36, selector_y, 1008, 1660 - selector_y)
        button_grid(page, 1700, full=True)

    simple_lists = {
        "settings_language": ("listbox", 400, 1200),
        "select_language": ("listbox", 400, 1200),
        "fastbootreboot": ("listbox", 400, 1000),
        "decrypt_users": ("listbox", 400, 800),
        "ota_parts": ("listbox", 400, 1250),
        "ota_flash_skipv": ("listbox", 400, 1250),
        "romdl_nx809j": ("listbox", 400, 900),
        "romdl_nx741j": ("listbox", 400, 900),
        "advancedwipe": ("partitionlist", 400, 1000),
        "partsdcardsel": ("partitionlist", 400, 900),
    }
    for name, (tag, y, h) in simple_lists.items():
        place(direct(pages[name], tag)[0], 36, y, 1008, h)
    language_list = direct(pages["settings_language"], "listbox")[0]
    language_list.set("style", "compact_listbox")
    language_header = language_list.find("text")
    if language_header is not None:
        language_list.remove(language_header)
    language_icon = language_list.find("icon")
    if language_icon is not None:
        language_list.remove(language_icon)
    button_grid(pages["settings"], 1100, full=True)
    button_grid(pages["settings_language"], 1650, full=True)
    button_grid(pages["romdl_nx809j"], 1350, full=True)
    button_grid(pages["romdl_nx741j"], 1350, full=True)
    button_grid(pages["advancedwipe"], 1450, full=True)
    button_grid(pages["partsdcardsel"], 1350, full=True)

    for name in ("settings_general", "settings_install", "settings_backup"):
        settings_icon = pages[name].find("listbox/icon")
        settings_icon.set("selected", "miuix_switch_true")
        settings_icon.set("unselected", "miuix_switch_false")

    page = pages["mount"]
    place(direct(page, "partitionlist")[0], 36, 400, 1008, 720)
    for button in direct(page, "button"):
        if button.attrib.get("style") == "checkbox":
            place(button, 72, 1160, 936, 100)
    button_grid(page, 1320)

    page = pages["backup"]
    for node in direct(page, "text"):
        value = node.findtext("text") or ""
        if "{@name=" in value:
            place(node, 86, 400)
        elif value == "%tw_backup_name%":
            place(node, 86, 480)
    place(direct(page, "partitionlist")[0], 36, 610, 1008, 730)
    button_grid(page, 1340)

    page = pages["restore_select"]
    place(direct(page, "partitionlist")[0], 36, 560, 1008, 690)
    for checkbox in direct(page, "checkbox"):
        place(checkbox, 72, 1300, 936, 100)
    button_grid(page, 1430, full=True)

    page = pages["backup_options"]
    for index, checkbox in enumerate(direct(page, "checkbox")):
        place(checkbox, 72, 400 + index * 125, 936, 100)
    for node in direct(page, "text"):
        if "current_boot_slot" in (node.findtext("text") or ""):
            node.set("style", "text_value")
            place(node, 86, 850)
    button_grid(page, 940)

    for name, positions in (("settings_screen", (590, 850)), ("settings_vibration", (440, 690, 940))):
        page = pages[name]
        sliders = direct(page, "slidervalue")
        for index, (slider, y) in enumerate(zip(sliders, positions)):
            place(slider, 72, y, 936)
            add_card(page, slider, y - 40, 220)

    page = pages["copylog"]
    checkboxes = direct(page, "checkbox")
    for index, checkbox in enumerate(checkboxes):
        place(checkbox, 72, 440 + index * 125, 936, 100)
    if checkboxes:
        add_card(page, checkboxes[0], 390, 420)

    for name in (
        "formatdata", "wlan_password", "backupname2", "backupencryption", "backupencryption2",
        "restore_decrypt", "renamebackup", "filemanagerrenamefile", "filemanagerrenamefolder",
        "filemanagerchmod", "decrypt", "decrypt_pin", "nxdl_url", "ota_url", "changeTwrpFolder",
    ):
        page = pages[name]
        inputs = direct(page, "input")
        if not inputs:
            continue
        field = inputs[0]
        has_tabs = any(node.attrib.get("name") == "tabs_backup" for node in direct(page, "template"))
        card_y = 550 if has_tabs else 400
        prompts = [node for node in direct(page, "text")
                   if node not in headers and node.find("placement") is not None
                   and node.find("placement").get("y") not in ("%row3_header_y%", "%row4_header_y%", None)]
        info_prompts = [node for node in prompts if "fail" not in node.attrib.get("style", "")]
        error_prompts = [node for node in prompts if "fail" in node.attrib.get("style", "")]
        rows = []
        for node in info_prompts:
            original_y = node.find("placement").get("y")
            if original_y not in rows:
                rows.append(original_y)
        for node in info_prompts:
            place(node, 86, card_y + 30 + rows.index(node.find("placement").get("y")) * 62)
        input_y = max(card_y + 130, card_y + 70 + len(rows) * 62)
        place(field, 72, input_y, 936, 120)
        error_y = input_y + 150
        for node in error_prompts:
            place(node, 86, error_y)
        card_bottom = error_y + 70 if error_prompts else input_y + 150
        first = info_prompts[0] if info_prompts else error_prompts[0] if error_prompts else field
        add_card(page, first, card_y - 10, card_bottom - card_y + 10)
        button_grid(page, card_bottom + 30, full=True)

    page = pages["flashimage_confirm"]
    detail_texts = [n for n in direct(page, "text") if n not in headers]
    for node, y in zip(detail_texts, (430, 490, 560, 620)):
        place(node, 86, y)
    if detail_texts:
        add_card(page, detail_texts[0], 400, 340)
    place(direct(page, "partitionlist")[0], 36, 780, 1008, 620)
    for button in direct(page, "button"):
        if button.attrib.get("style") == "checkbox":
            place(button, 72, 1450, 936, 100)

    page = pages["sideload"]
    checkboxes = direct(page, "checkbox")
    for index, checkbox in enumerate(checkboxes):
        place(checkbox, 72, 440 + index * 125, 936, 100)
    if checkboxes:
        add_card(page, checkboxes[0], 390, 300)

    page = pages["ota_flash"]
    place(direct(page, "fileselector")[0], 36, 400, 1008, 620)
    ota_notes = direct(page, "text")[1:]
    for node, y in zip(ota_notes, (1060, 1120, 1300)):
        node.set("style", "text_value")
        place(node, 86, y)
    for checkbox in direct(page, "checkbox"):
        place(checkbox, 72, 1210, 936, 90)
    button_grid(page, 1400, full=True)

    page = pages["select_storage"]
    for fill in direct(page, "fill"):
        p = fill.find("placement")
        if p is not None and p.get("w") == "%content_width%":
            place(fill, 36, 300, 1008, 1300)
    place(direct(page, "partitionlist")[0], 72, 400, 936, 800)
    for button in direct(page, "button"):
        if button.attrib.get("style") == "button_third_width":
            button.set("style", "miuix_primary_button")
            place(button, 72, 1280, 936, 120)

    page = pages["partsdcard"]
    part_texts = [n for n in direct(page, "text") if n not in headers]
    for node, y in zip(part_texts, (410, 470, 570, 630, 790, 850, 1010, 1070)):
        place(node, 86, y)
        if "Size" in (node.findtext("text") or "") or "File System" in (node.findtext("text") or ""):
            node.set("style", "text_value")
    if part_texts:
        add_card(page, part_texts[2], 530, 680)
    part_buttons = [b for b in direct(page, "button") if b.attrib.get("style") == "button_quarter_width"]
    for index, button in enumerate(part_buttons):
        row, right = divmod(index, 2)
        place(button, 850 if right else 72, 600 + row * 220, 130, 100)

    page = pages["decrypt_pattern"]
    pattern_notes = [n for n in direct(page, "text") if n not in headers]
    for node in pattern_notes:
        if "fail" in node.attrib.get("style", ""):
            place(node, 86, 480)
        else:
            place(node, 86, 410)
    pattern = direct(page, "patternpassword")[0]
    place(pattern, 270, 570, 540, 540)
    grid = [b for b in direct(page, "button") if b.attrib.get("style") == "button_quarter_width"]
    for index, button in enumerate(grid):
        place(button, 36 + index * 252, 1180, 234, 100)
    button_grid(page, 1370)

    page = pages["repackconfirm"]
    repack_details = [node for node in direct(page, "text")
                      if node not in headers and node.find("placement") is not None
                      and node.find("placement").get("y") not in ("%row3_header_y%", "%row4_header_y%", None)]
    for node, y in zip(repack_details, (430, 490, 560, 620)):
        place(node, 86, y)
    if repack_details:
        add_card(page, repack_details[0], 400, 340)
    for checkbox in direct(page, "checkbox"):
        place(checkbox, 72, 790, 936, 100)
    button_grid(page, 950, full=True)

    page = pages["filemanagerconfirm"]
    confirm_notes = [n for n in direct(page, "text") if n not in headers]
    for node, y in zip(confirm_notes, (430, 500, 590, 660, 760)):
        place(node, 86, y)
    if confirm_notes:
        add_card(page, confirm_notes[0], 400, 480)

    page = pages["restore_keymaster"]
    keymaster_notes = [node for node in direct(page, "text") if node.attrib.get("style") == "text_m_accent"]
    for node in keymaster_notes:
        y = 430 if "1=" in (node.findtext("text") or "") else 500
        place(node, 86, y)
    if keymaster_notes:
        add_card(page, keymaster_notes[0], 400, 230)

    page = pages["slideout"]
    consoles = direct(page, "console")
    if consoles:
        place(consoles[0], 36, 400, 1008, 1250)
        add_card(page, consoles[0], 400, 1250)

    page = pages["backup_options"]
    option_checks = direct(page, "checkbox")
    if option_checks:
        add_card(page, option_checks[0], 530, 420)

    for name in ("multiuser_warning", "installapp", "fixcontexts", "usb_mount", "extension"):
        page = pages[name]
        notes = [node for node in direct(page, "text")
                 if node not in headers and node.find("placement") is not None
                 and node.find("placement").get("y") not in ("%row3_header_y%", "%row4_header_y%", None)]
        rows = []
        for node in notes:
            original_y = node.find("placement").get("y")
            if original_y not in rows:
                rows.append(original_y)
        for node in notes:
            y = 440 + rows.index(node.find("placement").get("y")) * 72
            place(node, 86, y)
            if node.attrib.get("style") == "text_m_accent":
                node.set("style", "text_value")
        height = max(250, len(rows) * 72 + 80)
        if notes:
            add_card(page, notes[0], 400, height)
        for checkbox in direct(page, "checkbox"):
            place(checkbox, 72, 420 + height, 936, 100)
        button_grid(page, 460 + height, full=True)

    page = pages["decrypt_pattern"]
    pattern = direct(page, "patternpassword")[0]
    add_card(page, pattern, 540, 600)

    for name in ("flash_zip", "singleaction_page", "try_restore_decrypt", "restore_run", "filemanageraction", "trydecrypt", "canceldecrypt"):
        page = pages[name]
        for node in direct(page, "text"):
            p = node.find("placement")
            if p is not None and p.get("y") not in ("%row3_header_y%", "%row4_header_y%"):
                p.set("x", "86")
                p.attrib.pop("placement", None)

    page = pages["terminalcommand"]
    for terminal in direct(page, "terminal"):
        p = terminal.find("placement")
        if p is not None and p.get("h") == "%console_terminal_height%":
            place(terminal, 60, 260, 960, 1030)
            card = add_card(page, terminal, 240, 1070)
        elif p is not None:
            place(terminal, 60, 100, 960, 1740)
            card = add_card(page, terminal, 80, 1780)
        else:
            continue
        for condition in terminal.findall("condition"):
            card.insert(0, ET.Element("condition", condition.attrib))

    for name in ("action_page", "flash_sleep_and_reboot", "backup_run"):
        button_grid(pages[name], 1690, full=True)
    for name in ("flash_done", "action_complete", "fastboot"):
        button_grid(pages[name], 1580)

    page = pages["backup_run"]
    progress_notes = [node for node in direct(page, "text") if node not in headers]
    for node, y in zip(progress_notes, (1300, 1360, 1420)):
        place(node, 86, y)
        if "progress=" in (node.findtext("text") or ""):
            node.set("style", "text_section")

    page = pages["wlan"]
    for node in direct(page, "text"):
        value = node.findtext("text") or ""
        if "Network Disabled" in value:
            node.set("style", "text_m_fail")
            place(node, 86, 345)
        elif "wlan_log_hdr" in value:
            node.set("style", "text_value")
            node.find("text").text = "管理无线网络与连接状态"
    for action in direct(page, "action"):
        touch = action.find("touch")
        target = action.find(".//action[@function='page']")
        if touch is not None and touch.attrib.get("key") == "back" and target is not None:
            target.text = "main"
    log = direct(page, "borderedlogbox")[0]
    log.find("font").set("color", "#F2F2F7")
    button_grid(page, 1300)

    def info_rows(name, positions, card_height):
        page = pages[name]
        notes = [node for node in direct(page, "text") if node not in headers]
        for node, position in zip(notes, positions):
            x, y = position
            place(node, x, y)
            if node.attrib.get("style") == "text_m_accent":
                node.set("style", "text_value")
        if notes:
            add_card(page, notes[0], 400, card_height)

    info_rows("selectfilesystem", ((86, 430), (86, 500), (86, 580), (86, 640)), 300)
    info_rows("filemanageroptions", ((86, 430), (86, 500)), 180)
    info_rows("ota_menu", ((86, 430), (86, 500), (86, 610), (86, 670)), 340)

    page = pages["partitionoptions"]
    notes = [node for node in direct(page, "text")
             if node not in headers and placement(node).get("x") != "230"]
    detail_positions = {
        "part_mount_point": (86, 430), "part_curr_fs": (86, 510),
        "part_present_": (86, 590), "part_removable_": (560, 590),
        "part_size": (86, 670), "part_used": (86, 740),
        "part_free": (86, 810), "part_backup_size": (86, 880),
    }
    for node in notes:
        value = node.findtext("text") or ""
        key = next((key for key in detail_positions if key in value), None)
        if key:
            place(node, *detail_positions[key])
        if "part_mount_point" not in value and "part_curr_fs" not in value:
            node.set("style", "text_value")
    if notes:
        add_card(page, notes[0], 400, 570)

    page = pages["system_readonly"]
    notes = [node for node in direct(page, "text") if node not in headers]
    for node, y in zip(notes, (430, 510, 570, 630, 690, 750, 830, 890)):
        place(node, 86, y)
        if node.attrib.get("style") == "text_m_accent":
            node.set("style", "text_m")
    if notes:
        add_card(page, notes[0], 400, 580)
    for checkbox in direct(page, "checkbox"):
        place(checkbox, 72, 1040, 936, 100)

    tab_pages = ("backup", "backup_options", "backupname2", "backupencryption", "backupencryption2")
    for name in tab_pages:
        page = pages[name]
        tab_buttons = [node for node in direct(page, "button") if node.attrib.get("style") == "tab"]
        for button in tab_buttons:
            original_x = placement(button).get("x")
            column = 2 if "col3" in original_x else 1 if "col2" in original_x else 0
            place(button, 36 + column * 336, 410, 336, 96)
        indicators = [node for node in direct(page, "fill")
                      if placement(node).get("y") == "%row_tab_y%"]
        for indicator in indicators:
            original_x = placement(indicator).get("x")
            column = 2 if "col3" in original_x else 1 if "col2" in original_x else 0
            place(indicator, 76 + column * 336, 498, 256, 4)

    page = pages["backup"]
    name_button = next(node for node in direct(page, "button")
                       if not node.attrib.get("style") and node.findtext("text") is None)
    place(name_button, 36, 540, 1008, 160)
    backup_details = []
    for node in direct(page, "text"):
        value = node.findtext("text") or ""
        if "{@name=" in value:
            node.set("style", "text_section")
            place(node, 86, 555)
            backup_details.append(node)
        elif value == "%tw_backup_name%":
            place(node, 86, 625)
            backup_details.append(node)
    if backup_details:
        add_card(page, backup_details[0], 540, 160)
    partition_list = direct(page, "partitionlist")[0]
    for value, y, style in (
        ("备份内容", 740, "text_section"),
        ("启动分区用于恢复引导；data 分区包含应用及其数据。", 800, "text_value"),
    ):
        note = ET.Element("text", {"style": style})
        ET.SubElement(note, "placement", {"x": "86", "y": str(y)})
        ET.SubElement(note, "text").text = value
        page.insert(list(page).index(partition_list), note)
    place(partition_list, 36, 860, 1008, 440)
    for button in action_buttons(page):
        button.set("style", "miuix_compact_button")
        placement(button).set("h", "96")

    page = pages["backup_options"]
    for index, checkbox in enumerate(direct(page, "checkbox")):
        place(checkbox, 72, 560 + index * 125, 936, 100)
    for node in direct(page, "text"):
        if "current_boot_slot" in (node.findtext("text") or ""):
            place(node, 86, 990)
    button_grid(page, 1070)
    for button in action_buttons(page):
        button.set("style", "miuix_compact_button")
        placement(button).set("h", "96")

    page = pages["restore_select"]
    restore_notes = [node for node in direct(page, "text") if node not in headers]
    for node, y in zip(restore_notes, (555, 625)):
        place(node, 86, y)
    place(direct(page, "partitionlist")[0], 36, 740, 1008, 510)
    name_button = next(node for node in direct(page, "button")
                       if not node.attrib.get("style") and node.findtext("text") is None)
    place(name_button, 36, 540, 1008, 160)
    if restore_notes:
        add_card(page, restore_notes[0], 540, 160)

    for name, list_tag in (("select_language", "listbox"),):
        page = pages[name]
        for fill in list(direct(page, "fill")):
            p = fill.find("placement")
            if p is not None and p.get("w") == "%content_width%":
                page.remove(fill)
        list_node = direct(page, list_tag)[0]
        place(list_node, 72, 400, 936, 900)
        if list_tag == "wlanlist":
            add_card(page, list_node, 380, 940)
        for button in direct(page, "button"):
            if button.attrib.get("style") == "button_third_width":
                button.set("style", "miuix_primary_button")
                place(button, 72, 1360, 936, 120)
    for fill in list(direct(pages["select_storage"], "fill")):
        p = fill.find("placement")
        if p is not None and p.get("w") == "%content_width%":
            pages["select_storage"].remove(fill)

    for name in ("ota_parts", "ota_flash_skipv"):
        notes = [node for node in direct(pages[name], "text") if node not in headers]
        for node in notes:
            node.set("style", "text_value")
            place(node, 86, 345)

    page = pages["settings_vibration"]
    for node in direct(page, "text"):
        if "vibration_disabled" in (node.findtext("text") or ""):
            node.set("style", "text_m_fail")
            place(node, 86, 345)

    page = pages["restore_run"]
    for node, y in zip([n for n in direct(page, "text") if n not in headers], (1300, 1370)):
        place(node, 86, y)

    page = pages["advancedwipe"]
    for node in direct(page, "text"):
        if "invalid_part_sel" in (node.findtext("text") or ""):
            place(node, 86, 1420)
    button_grid(page, 1510, full=True)

    page = pages["partsdcardsel"]
    for node in direct(page, "text"):
        if "invalid_partsd_sel" in (node.findtext("text") or ""):
            place(node, 86, 1330)
    button_grid(page, 1440, full=True)

    page = pages["decrypt_users"]
    for node in direct(page, "text"):
        if node not in headers:
            node.set("style", "text_value")
            place(node, 86, 345)
    place(direct(page, "listbox")[0], 36, 400, 1008, 900)
    button_grid(page, 1360, full=True)

    ET.indent(root, space="\t")
    return ET.tostring(root, encoding="unicode").replace(" />", "/>")


def audit_page_bounds(xml):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)
    visual_tags = {"text", "button", "listbox", "fileselector", "partitionlist", "input", "slider", "slidervalue"}
    for page in root.findall(".//page"):
        name = page.attrib["name"]
        if not any(node.tag in visual_tags for node in page):
            continue
        for node in page:
            if node.tag not in visual_tags:
                continue
            p = node.find("placement")
            if p is None:
                continue
            try:
                x, y = int(p.get("x", "0")), int(p.get("y", "0"))
            except ValueError:
                continue
            assert x >= 0 and y >= 0 and x <= 1080 and y < 1920, f"{name}/{node.tag}: 坐标越界 {x},{y}"


def make_portrait_xml(source):
    xml = Path(source).read_text()
    xml = style_card_backgrounds(xml)
    for name in ("backup_run", "restore_run"):
        start, end, operation_page = page_block(xml, name)
        operation_page = operation_page.replace('<template name="console"/>', '<template name="console_compact"/>', 1)
        xml = xml[:start] + operation_page + xml[end:]
    xml = make_main_page(xml)
    xml = make_settings_overview(xml)
    xml = make_wlan_pages(xml)
    xml = make_advanced_page(xml)
    xml = make_reboot_pages(xml)
    xml = make_theme_center_page(xml)
    xml = make_wipe_page(xml)
    xml = make_confirm_page(xml)
    xml = add_about_page(xml)
    for name, start_y in (
        ("selectfilesystem", 760),
        ("filemanageroptions", 640),
        ("ota_menu", 820),
        ("extension_menu", 480),
        ("partitionoptions", 1030),
        ("romdl", 480),
        ("system_readonly", 1210),
    ):
        xml = make_action_list_page(xml, name, start_y)
    xml = refine_remaining_pages(xml)
    xml = add_card_backgrounds(xml)
    xml = re.sub(
        r'<fill color="%background_color%">(\s*<placement x="%indent%" y="row5_y" w="%content_width%" h="%dialog_height%"/>)',
        r'<fill color="%card_color%">\1',
        xml,
    )
    xml = re.sub(
        r'<fill color="%background_color%">(\s*<placement x="0" y="%row2_header_y%" w="%screen_width%" h="%slideout_bg_height%"/>)',
        r'<fill color="%card_color%">\1',
        xml,
    )
    xml = xml.replace('<fill color="%text_color%">', '<fill color="%accent_color%">')
    audit_page_bounds(xml)
    return xml


def copy_languages(theme, tmp):
    for directory in (tmp, tmp / "languages"):
        directory.mkdir(exist_ok=True)
    for source in (theme / "common/languages").glob("*.xml"):
        for destination in (tmp / source.name, tmp / "languages" / source.name):
            text = source.read_text().replace("RobotoCondensed-Regular.ttf", "MiSansVF.ttf")
            text = text.replace("DroidSansMono.ttf", "KirkMono-Regular.ttf")
            text = text.replace('name="install_reboot"version=', 'name="install_reboot" version=')
            destination.write_text(text)
    for source in (theme / "extra-languages/languages").glob("*.xml"):
        for destination in (tmp / source.name, tmp / "languages" / source.name):
            text = source.read_text()
            text = text.replace("RobotoCondensed-Regular.ttf", "MiSansVF.ttf")
            text = text.replace("DroidSansMono.ttf", "KirkMono-Regular.ttf")
            if source.name != "lk.xml":
                text = re.sub(r"NotoSansCJK[A-Za-z-]+\.ttf", "MiSansVF.ttf", text)
                text = re.sub(
                    r'(<resource[^>]*name="fixed"[^>]*>)',
                    lambda m: re.sub(r'filename="[^"]+"', 'filename="KirkMono-Regular.ttf"', m.group(1)),
                    text,
                )
            destination.write_text(text)


def make_splash_assets(repo, theme):
    output = repo / "themes/skyward"
    output.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGBA", (1000, 340), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(output / "fonts/MiSansVF.ttf"), 172)
    draw.text((500, 145), "Skyward", font=font, fill=rgba(TEXT), anchor="mm")
    draw.rounded_rectangle((385, 262, 615, 276), radius=7, fill=rgba(ACCENT))
    image.save(output / "splashlogo.png")
    teamwin = Image.open(theme / "portrait_hdpi/images/splashteamwin.png").convert("RGBA")
    teamwin_path = output / "splashteamwin.png"
    teamwin.save(teamwin_path)
    tint(teamwin_path, SUBTITLE)


def write_zip(tmp, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(tmp.rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(tmp).as_posix(), (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, path.read_bytes())


def size_card_resources(portrait, ui):
    variables = dict(re.findall(r'<variable name="([^"]+)" value="([^"]+)"/>', ui))
    sizes = set()

    def dimension(value):
        if value.startswith("%"):
            value = variables[value[1:-1]]
        return int(value)

    def replace(match):
        width = dimension(match.group(2))
        height = dimension(match.group(3))
        name = f"skyward_card_{width}x{height}"
        sizes.add((width, height))
        return f'<image resource="{name}"/>\n{match.group(1)}'

    portrait = re.sub(
        r'<image resource="skyward_list_card"/>\n(\s*<placement[^>]*w="([^"]+)" h="([^"]+)"/>)',
        replace,
        portrait,
    )
    assert 'resource="skyward_list_card"' not in portrait
    declarations = "\n".join(
        f'\t\t<image name="skyward_card_{w}x{h}" filename="skyward_card_{w}x{h}"/>'
        for w, h in sorted(sizes)
    )
    ui = ui.replace("\t</resources>", declarations + "\n\t</resources>", 1)
    return portrait, ui, sizes


ICON_COLORS = {name: ACCENT for name in ICON_NAMES}


def draw_app_icon(name, color):
    scale = 4
    size = 84 * scale
    base = rgba(color)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gradient = Image.new("RGBA", (size, size))
    pixels = gradient.load()
    for y in range(size):
        light = 16 * (1 - y / (size - 1))
        for x in range(size):
            pixels[x, y] = tuple(min(255, round(c + light)) for c in base[:3]) + (255,)
    mask = squircle((size, size), "#FFFFFF", 22 * scale).getchannel("A")
    image.paste(gradient, (0, 0), mask)
    draw = ImageDraw.Draw(image)

    def points(values):
        return tuple(round(value * scale) for value in values)

    def line(values, width=4, fill="#FFFFFF"):
        draw.line(points(values), fill=rgba(fill), width=width * scale, joint="curve")

    def ellipse(box, width=0, fill=None):
        draw.ellipse(points(box), fill=rgba(fill) if fill else None,
                     outline=rgba("#FFFFFF") if width else None, width=width * scale)

    def rectangle(box, width=0, fill=None, radius=0):
        method = draw.rounded_rectangle if radius else draw.rectangle
        method(points(box), radius=radius * scale, fill=rgba(fill) if fill else None,
               outline=rgba("#FFFFFF") if width else None, width=width * scale)

    def polygon(values, fill="#FFFFFF"):
        draw.polygon([points(pair) for pair in values], fill=rgba(fill))

    def arc(box, start, end, width=4):
        draw.arc(points(box), start=start, end=end, fill=rgba("#FFFFFF"), width=width * scale)

    if name == "install":
        line((42, 18, 42, 48), 5)
        line((29, 38, 42, 51, 55, 38), 5)
        line((20, 49, 20, 62, 64, 62, 64, 49), 5)
    elif name == "backup":
        rectangle((20, 25, 64, 66), width=4, radius=5)
        rectangle((25, 17, 59, 28), fill="#FFFFFF", radius=3)
        rectangle((33, 46, 51, 53), fill="#FFFFFF", radius=2)
    elif name == "restore":
        arc((17, 17, 67, 67), 40, 320, 5)
        polygon(((17, 20), (17, 38), (34, 32)))
        line((42, 27, 42, 43, 53, 50), 4)
    elif name == "mount":
        rectangle((17, 20, 67, 39), width=4, radius=5)
        rectangle((17, 45, 67, 64), width=4, radius=5)
        line((25, 30, 32, 30), 4)
        line((25, 54, 32, 54), 4)
        ellipse((54, 27, 58, 31), fill="#FFFFFF")
        ellipse((54, 52, 58, 56), fill="#FFFFFF")
    elif name == "wipe":
        line((20, 25, 64, 25), 5)
        line((35, 18, 49, 18), 5)
        line((25, 30, 29, 66, 55, 66, 59, 30), 4)
        line((36, 38, 37, 56), 3)
        line((48, 38, 47, 56), 3)
    elif name == "gear":
        teeth = []
        import math
        for index in range(48):
            angle = -math.pi / 2 + index * math.tau / 48
            radius = 28 if index % 6 in (0, 1, 5) else 23
            teeth.append((42 + radius * math.cos(angle), 42 + radius * math.sin(angle)))
        polygon(teeth)
        ellipse((29, 29, 55, 55), fill=color)
    elif name == "power":
        arc((19, 22, 65, 68), 135, 405, 5)
        line((42, 14, 42, 42), 5)
    elif name == "globe":
        ellipse((15, 15, 69, 69), width=4)
        ellipse((30, 15, 54, 69), width=3)
        line((17, 42, 67, 42), 3)
        arc((21, 24, 63, 53), 180, 360, 3)
        arc((21, 31, 63, 60), 0, 180, 3)
    elif name == "clock":
        ellipse((16, 16, 68, 68), width=4)
        line((42, 26, 42, 43, 54, 50), 4)
        ellipse((39, 39, 45, 45), fill="#FFFFFF")
    elif name == "terminal":
        rectangle((15, 18, 69, 66), width=4, radius=7)
        line((25, 32, 35, 42, 25, 52), 4)
        line((42, 52, 58, 52), 4)
    elif name == "usb":
        line((42, 63, 42, 22), 4)
        line((42, 45, 28, 34, 28, 27), 4)
        line((42, 52, 57, 42, 57, 34), 4)
        polygon(((42, 14), (34, 26), (50, 26)))
        ellipse((23, 20, 33, 30), fill="#FFFFFF")
        rectangle((52, 27, 62, 37), fill="#FFFFFF", radius=2)
        ellipse((36, 59, 48, 71), fill="#FFFFFF")
    elif name == "usb_drive":
        rectangle((26, 12, 58, 43), width=4, radius=4)
        rectangle((18, 38, 66, 70), width=4, radius=7)
        line((50, 54, 57, 54), 4)
    elif name == "layers":
        for y in (22, 35, 48):
            line((18, y + 8, 42, y + 20, 66, y + 8, 42, y - 4, 18, y + 8), 4)
    elif name == "phone":
        rectangle((25, 10, 59, 74), width=4, radius=8)
        line((35, 18, 49, 18), 3)
        line((37, 65, 47, 65), 3)
    elif name == "lock":
        arc((27, 13, 57, 47), 180, 360, 5)
        line((27, 30, 27, 40), 5)
        line((57, 30, 57, 40), 5)
        rectangle((19, 37, 65, 70), fill="#FFFFFF", radius=7)
        ellipse((39, 47, 45, 53), fill=color)
        line((42, 52, 42, 60), 3, color)
    elif name == "more":
        for x in (23, 42, 61):
            ellipse((x - 5, 37, x + 5, 47), fill="#FFFFFF")
    elif name == "folder":
        polygon(((14, 23), (34, 23), (40, 30), (70, 30), (66, 66), (18, 66)))
        line((18, 35, 66, 35), 3, color)
    elif name == "log":
        rectangle((21, 12, 63, 72), width=4, radius=5)
        for y, end in ((28, 54), (40, 54), (52, 47)):
            line((30, y, end, y), 3)
    elif name == "shield":
        line((42, 12, 66, 22, 63, 48, 55, 61, 42, 71, 29, 61, 21, 48, 18, 22, 42, 12), 4)
        line((30, 42, 39, 51, 55, 33), 4)
    elif name == "wlan":
        arc((13, 19, 71, 67), 220, 320, 5)
        arc((24, 32, 60, 65), 220, 320, 5)
        arc((34, 44, 50, 62), 220, 320, 5)
        ellipse((38, 57, 46, 65), fill="#FFFFFF")
    elif name == "battery":
        rectangle((14, 25, 66, 59), width=4, radius=6)
        rectangle((67, 34, 71, 50), fill="#FFFFFF", radius=2)
        rectangle((21, 32, 52, 52), fill="#FFFFFF", radius=3)
    return image.resize((84, 84), Image.Resampling.LANCZOS)


def generate_assets(repo, theme, tmp, card_sizes):
    for source in (theme / "portrait_hdpi/images").glob("*.png"):
        shutil.copyfile(source, tmp / "images" / source.name)
    for name in ("back", "home", "console", "kb_hide", "kb_show", "backspace", "shift", "shift_fill", "space",
                 "kb_arrow_up", "kb_arrow_down", "kb_arrow_left", "kb_arrow_right", "cursor"):
        tint(tmp / "images" / f"{name}.png", ACCENT)
    for name in ("tab_general", "tab_timezone", "tab_display", "tab_vibration", "tab_language", "folder", "sort_asc", "sort_desc"):
        tint(tmp / "images" / f"{name}.png", ACCENT)
    tint(tmp / "images/file.png", ACCENT)
    tint(tmp / "images/unlock_icon.png", ACCENT)
    tint(tmp / "images/splashteamwin.png", SUBTITLE)

    for name in ("main_button", "tab_3", "tab_4"):
        path = tmp / "images" / f"{name}.png"
        size = Image.open(path).size
        squircle(size, BUTTON, 48).save(path)
    squircle((504, 120), BUTTON, 40).save(tmp / "images/main_button_half_height.png")
    squircle((1008, 120), BUTTON, 40).save(tmp / "images/main_button_half_height_full_width.png")
    squircle((1008, 120), ACCENT, 40).save(tmp / "images/miuix_button_primary.png")
    squircle((492, 96), BUTTON, 32).save(tmp / "images/miuix_button_compact.png")
    squircle((234, 80), BUTTON, 28).save(tmp / "images/miuix_button_offset.png")
    squircle((1008, 600), CARD, 48).save(tmp / "images/skyward_list_card.png")
    squircle((1008, 1120), CARD, 40).save(tmp / "images/skyward_console_card.png")
    squircle((1008, 880), CARD, 40).save(tmp / "images/skyward_compact_console_card.png")
    squircle((1008, 116), BUTTON, 48).save(tmp / "images/skyward_tab_card.png")
    rounded((1008, 96), BUTTON, 48).save(tmp / "images/skyward_search_card.png")
    search_icon = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    search_draw = ImageDraw.Draw(search_icon)
    search_draw.ellipse((4, 4, 32, 32), outline=rgba(ACCENT), width=3)
    search_draw.line((30, 30, 43, 43), fill=rgba(ACCENT), width=3)
    search_icon.save(tmp / "images/skyward_search_icon.png")
    for width, height in card_sizes:
        squircle((width, height), CARD, min(48, height // 2)).save(
            tmp / "images" / f"skyward_card_{width}x{height}.png"
        )
    rounded((1008, 64), TRACK, 30).save(tmp / "images/progress_empty.png")
    rounded((1008, 64), ACCENT, 30).save(tmp / "images/progress_fill.png")
    rounded((936, 8), TRACK, 4).save(tmp / "images/skyward_value_track.png")
    tint(tmp / "images/fab_selectfolder.png", ACCENT)
    for name, color in (
        ("slider", BUTTON), ("slider_used", ACCENT),
        ("slider_danger", DANGER_CONTAINER), ("slider_danger_used", DANGER),
    ):
        track = rounded((936, 112), color, 56)
        if name in ("slider", "slider_danger"):
            ImageDraw.Draw(track).rounded_rectangle(
                (1, 1, 934, 110), radius=55, outline=rgba(OUTLINE), width=2
            )
        track.save(tmp / "images" / f"{name}.png")
    for name, color, arrow in (
        ("slider_touch", "#FFFFFF", ACCENT),
        ("slider_danger_touch", DANGER, "#FFFFFF"),
    ):
        touch = rounded((112, 112), color, 56)
        draw = ImageDraw.Draw(touch)
        if name == "slider_touch":
            draw.rounded_rectangle((1, 1, 110, 110), radius=55, outline=rgba(OUTLINE), width=2)
        draw.line((38, 56, 74, 56), fill=arrow, width=6)
        draw.line((56, 38, 74, 56, 56, 74), fill=arrow, width=6, joint="curve")
        touch.save(tmp / "images" / f"{name}.png")
    Image.new("RGBA", (30, 48), (0, 0, 0, 0)).save(tmp / "images/skyward_list_blank.png")
    check_icon(True).save(tmp / "images/checkbox_true.png")
    check_icon(False).save(tmp / "images/checkbox_false.png")
    radio_icon(True).save(tmp / "images/radio_true.png")
    radio_icon(False).save(tmp / "images/radio_false.png")
    for selected in (True, False):
        radio_icon(selected).resize((40, 40), Image.Resampling.LANCZOS).save(
            tmp / "images" / f"skyward_radio_{str(selected).lower()}.png"
        )
        check_icon(selected).resize((48, 48), Image.Resampling.LANCZOS).save(
            tmp / "images" / f"skyward_choice_{str(selected).lower()}.png"
        )
    for selected in (True, False):
        toggle = rounded((147, 84), ACCENT if selected else TRACK, 42)
        x = 75 if selected else 12
        ImageDraw.Draw(toggle).ellipse((x, 12, x + 60, 72), fill="white")
        toggle.save(tmp / "images" / f"miuix_switch_{str(selected).lower()}.png")

    back = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    ImageDraw.Draw(back).line((44, 14, 24, 36, 44, 58), fill=rgba(ACCENT), width=5, joint="curve")
    back.save(tmp / "images/skyward_back.png")
    chevron = Image.new("RGBA", (30, 48), (0, 0, 0, 0))
    ImageDraw.Draw(chevron).line((6, 6, 22, 24, 6, 42), fill=rgba(ACCENT), width=3, joint="curve")
    chevron.save(tmp / "images/skyward_chevron.png")
    handle = Image.new("RGBA", (56, 56), (0, 0, 0, 0))
    ImageDraw.Draw(handle).ellipse((1, 1, 54, 54), fill="#FFFFFF", outline=OUTLINE, width=2)
    handle.save(tmp / "images/handle.png")

    for name in ICON_NAMES:
        icon = draw_app_icon(name, ICON_COLORS[name])
        icon.save(repo / f"themes/skyward/icons/{name}.png")
        icon.save(tmp / "images" / f"skyward_{name}.png")
    for alias, name in ALIASES.items():
        shutil.copyfile(tmp / "images" / f"skyward_{name}.png", tmp / "images" / f"skyward_{alias}.png")

    for name in ("RobotoCondensed-Regular.ttf", "DroidSansMono.ttf"):
        shutil.copyfile(theme / "common/fonts" / name, tmp / "fonts" / name)
    shutil.copyfile(repo / "themes/skyward/fonts/MiSansVF.ttf", tmp / "fonts/MiSansVF.ttf")
    for name in ("KirkMono-Regular.ttf", "KirkMono-OFL.txt"):
        shutil.copyfile(repo / f"themes/skyward/fonts/{name}", tmp / "fonts" / name)
    for source in (theme / "extra-languages/fonts").glob("*"): 
        if not source.name.startswith("NotoSansCJK"):
            shutil.copyfile(source, tmp / "fonts" / source.name)


def main():
    root = Path(sys.argv[1]).resolve()
    output = Path(sys.argv[2]).resolve()
    theme = root / "bootable/recovery/gui/theme"
    repo = root / "device/zte/sm88XX"
    tmp = Path("/tmp/skyward_theme")
    if tmp.exists():
        shutil.rmtree(tmp)
    (tmp / "images").mkdir(parents=True)
    (tmp / "fonts").mkdir()
    portrait, ui, card_sizes = size_card_resources(
        make_portrait_xml(theme / "common/portrait.xml"),
        make_ui_xml(theme / "portrait_hdpi/ui.xml", root),
    )
    (tmp / "portrait.xml").write_text(portrait)
    (tmp / "ui.xml").write_text(ui)
    generate_assets(repo, theme, tmp, card_sizes)
    copy_languages(theme, tmp)
    make_splash_assets(repo, theme)
    shutil.copyfile(repo / "themes/skyward/splashlogo.png", tmp / "images/skyward_splash.png")
    shutil.copyfile(repo / "themes/skyward/splashteamwin.png", tmp / "images/skyward_teamwin.png")
    write_zip(tmp, output)
    print(f"已生成 {output} ({output.stat().st_size} 字节)")


if __name__ == "__main__":
    main()
