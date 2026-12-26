#!/usr/bin/env python3
import re
import shutil
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = "#F3F3F3"
CARD = "#FFFFFF"
TEXT = "#000000"
SUBTITLE = "#666666"
VALUE = "#999999"
ACCENT = "#4A80F7"
BUTTON = "#FFFFFF"
BUTTON_TEXT = "#000000"
TRACK = "#F0F0F0"
SEARCH = "#E5E5E5"
DANGER = "#E6423C"
DANGER_CONTAINER = "#FDECEB"
CHEVRON = "#B2B2B2"
OUTLINE = "#E5E5E5"
DIVIDER = "#E5E5EA"
KEYBOARD_PANEL = "#E0E2E7"
KEYBOARD_KEY = "#FFFFFF"
KEYBOARD_SIDE = "#C1C6CF"
ROUND = "#F2F2F2"
ROUND_MARK = "#A9A9A9"
DARK = False
ICON_NAMES = (
    "install", "backup", "restore", "mount", "wipe", "gear", "power", "globe",
    "clock", "terminal", "usb", "usb_drive", "layers", "phone", "lock", "more",
    "folder", "log", "shield", "wlan", "battery", "avb", "users", "partition",
    "fix_context", "inject", "ramdisk", "flash_current", "kernel", "bootloop",
    "install_app", "uninstall_app", "unmap", "merge", "theme_stock",
    "theme_keqing", "theme_skyward",
)
ALIASES = {"settings": "gear", "advanced": "more", "reboot": "power"}


def configure_palette(dark):
    global BG, CARD, TEXT, SUBTITLE, VALUE, ACCENT, BUTTON, BUTTON_TEXT
    global TRACK, SEARCH, DANGER, DANGER_CONTAINER, CHEVRON, OUTLINE, DIVIDER, DARK
    global KEYBOARD_PANEL, KEYBOARD_KEY, KEYBOARD_SIDE, ROUND, ROUND_MARK
    DARK = dark
    if dark:
        BG, CARD, TEXT = "#000000", "#1C1C1C", "#EDEDED"
        SUBTITLE, VALUE, ACCENT = "#8C8C8C", "#808080", "#5488F8"
        BUTTON, BUTTON_TEXT = "#1C1C1C", "#EDEDED"
        TRACK, SEARCH = "#2E2E2E", "#1C1C1C"
        DANGER, DANGER_CONTAINER = "#FF5C54", "#341818"
        CHEVRON, OUTLINE, DIVIDER = "#4D4D4D", "#3A3A3A", "#2C2C2C"
        KEYBOARD_PANEL, KEYBOARD_KEY, KEYBOARD_SIDE = "#121212", "#3A3A3A", "#262626"
        ROUND, ROUND_MARK = "#292929", "#767676"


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
        draw.ellipse((15, 15, 81, 81), outline=rgba(OUTLINE), width=5)
    return image


def radio_icon(selected):
    return check_icon(selected)


def replace_variables(xml):
    values = {
        "background_color": BG,
        "search_color": SEARCH,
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
        f'\t\t<variable name="search_color" value="{SEARCH}"/>\n'
        f'\t\t<variable name="subtitle_color" value="{SUBTITLE}"/>\n'
        f'\t\t<variable name="value_color" value="{VALUE}"/>\n'
        '\t\t<variable name="background_color"',
        1,
    )


def template_block(xml, name):
    match = re.search(rf'\t\t<template name="{name}">.*?\t\t</template>\n', xml, re.S)
    assert match, name
    return match


def make_ui_xml(source, root):
    xml = Path(source).read_text()
    built = root / "out/target/product/NX819J/recovery/root/twres/ui.xml"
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
    xml = xml.replace("<author>TeamWin</author>", "<author>情若相惜 ღ</author>")
    xml = xml.replace("<title>Backup Naowz</title>", "<title>Skyward</title>")
    xml = xml.replace(
        "<description>Default basic theme</description>",
        "<description>Skyward Recovery layout for TWRP</description>",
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
        '\t\t<font name="font_status" filename="MiSansVF.ttf" size="28"/>\n'
        '\t\t<font name="font_battery" filename="MiSansVF.ttf" size="22"/>\n'
        '\t\t<font name="font_value" filename="MiSansVF.ttf" size="42"/>\n'
        '\t\t<font name="font_compact" filename="MiSansVF.ttf" size="38"/>\n'
        '\t\t<font name="font_label" filename="MiSansVF.ttf" size="40"/>\n'
        '\t\t<font name="fixed"',
        1,
    )
    resources = ['\t\t<image name="skyward_list_card" filename="skyward_list_card"/>',
                 '\t\t<image name="skyward_console_card" filename="skyward_console_card"/>',
                 '\t\t<image name="skyward_compact_console_card" filename="skyward_compact_console_card"/>',
                 '\t\t<image name="skyward_tab_card" filename="skyward_tab_card"/>',
                 '\t\t<image name="skyward_value_track" filename="skyward_value_track"/>',
                 '\t\t<image name="skyward_value_fill" filename="skyward_value_fill"/>',
                 '\t\t<image name="skyward_search_card" filename="skyward_search_card"/>',
                 '\t\t<image name="skyward_search_field" filename="skyward_search_field"/>',
                 '\t\t<image name="skyward_search_cancel" filename="skyward_search_cancel" retainaspect="1"/>',
                 '\t\t<image name="skyward_search_clear" filename="skyward_search_clear" retainaspect="1"/>',
                 '\t\t<image name="skyward_search_icon" filename="skyward_search_icon" retainaspect="1"/>',
                 '\t\t<image name="skyward_device_avatar" filename="skyward_device_avatar" retainaspect="1"/>',
                 '\t\t<image name="skyward_theme_light" filename="skyward_theme_light"/>',
                 '\t\t<image name="skyward_theme_dark" filename="skyward_theme_dark"/>',
                 '\t\t<image name="skyward_theme_selected" filename="skyward_theme_selected"/>',
                 '\t\t<image name="skyward_about_bg" filename="skyward_about_bg"/>',
                 '\t\t<image name="skyward_signature" filename="skyward_signature" retainaspect="1"/>',
                 '\t\t<image name="skyward_status_lock" filename="skyward_status_lock" retainaspect="1"/>',
                 '\t\t<image name="skyward_status_unlock" filename="skyward_status_unlock" retainaspect="1"/>',
                 '\t\t<image name="skyward_status_battery" filename="skyward_status_battery"/>',
                 '\t\t<image name="skyward_status_bolt" filename="skyward_status_bolt" retainaspect="1"/>',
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
                 '\t\t<image name="skyward_mount_switch_true" filename="skyward_mount_switch_true" retainaspect="1"/>',
                 '\t\t<image name="skyward_mount_switch_false" filename="skyward_mount_switch_false" retainaspect="1"/>',
                 '\t\t<image name="slider_danger" filename="slider_danger"/>',
                 '\t\t<image name="slider_danger_used" filename="slider_danger_used"/>',
                 '\t\t<image name="slider_danger_touch" filename="slider_danger_touch"/>',
                 '\t\t<image name="skyward_confirm" filename="skyward_confirm"/>',
                 '\t\t<image name="skyward_confirm_used" filename="skyward_confirm_used"/>',
                 '\t\t<image name="skyward_confirm_touch" filename="skyward_confirm_touch"/>']
    resources.append('\t\t<image name="skyward_battery_charging" filename="skyward_battery_charging" retainaspect="1"/>')
    resources += [
        f'\t\t<image name="skyward_battery_{level}" filename="skyward_battery_{level}" retainaspect="1"/>'
        for level in (0, 10, 20, 30, 50, 70, 90, 100)
    ]
    resources += [
        f'\t\t<image name="skyward_{name}" filename="skyward_{name}" retainaspect="1"/>'
        for name in (*ICON_NAMES, *ALIASES)
    ]
    resources += [
        f'\t\t<image name="skyward_spec_{name}" filename="skyward_spec_{name}" retainaspect="1"/>'
        for name in ("phone", "chip", "ram", "resolution", "storage", "codename", "slot", "data")
    ]
    wlan_cards = (
        "skyward_wlan_joined_card", "skyward_wlan_primary_half",
        "skyward_wlan_secondary_half", "skyward_wlan_danger_half",
    )
    resources += [
        f'\t\t<image name="{name}" filename="{name}"/>'
        for name in wlan_cards
    ]
    wlan_images = (
        "skyward_wlan_lock", "skyward_wlan_lock_lit",
        "skyward_wlan_round", "skyward_wlan_round_lit",
        "skyward_wlan_fan_0", "skyward_wlan_fan_1", "skyward_wlan_fan_2", "skyward_wlan_fan_3",
        "skyward_wlan_fan_lit_0", "skyward_wlan_fan_lit_1",
        "skyward_wlan_fan_lit_2", "skyward_wlan_fan_lit_3",
        "skyward_wlan_tag_5g", "skyward_wlan_tag_6g", "skyward_wlan_tag_24_5",
        "skyward_wlan_tag_5_6", "skyward_wlan_tag_24_6", "skyward_wlan_tag_24_5_6",
    )
    resources += [
        f'\t\t<image name="{name}" filename="{name}" retainaspect="1"/>'
        for name in wlan_images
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
\t\t\t\t<fill color="%background_color%"/>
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

    def replace_status(template, is_home=False):
        background = '\t\t\t<background color="%background_color%"/>\n'
        start = template.index(background) + len(background)
        marker = anchor if is_home else '\t\t\t<button>'
        end = template.index(marker, start)
        battery = []
        charging_condition = '\t\t\t\t<condition var1="tw_battery_charging" var2="1"/>\n'
        battery.append(image("skyward_battery_charging", 994, 18, 62, 36, charging_condition))
        battery.append(f'''\t\t\t<text color="#FFFFFF">
{charging_condition}\t\t\t\t<font resource="font_battery"/>
\t\t\t\t<placement x="1022" y="31" placement="4"/>
\t\t\t\t<text>%tw_battery_level%</text>
\t\t\t</text>''')
        battery.append(image("skyward_status_bolt", 1062, 22, 20, 28, charging_condition))
        ranges = ((0, None, 0), (10, 0, 11), (20, 10, 21), (30, 20, 31),
                  (50, 30, 51), (70, 50, 71), (90, 70, 91), (100, 90, None))
        for level, minimum, maximum in ranges:
            conditions = '\t\t\t\t<condition var1="tw_battery_charging" var2="0"/>\n'
            if minimum is None:
                conditions += '\t\t\t\t<condition var1="tw_battery_level" var2="0"/>\n'
            else:
                conditions += f'\t\t\t\t<condition var1="tw_battery_level" op="&gt;" var2="{minimum}"/>\n'
            if maximum is not None:
                conditions += f'\t\t\t\t<condition var1="tw_battery_level" op="&lt;" var2="{maximum}"/>\n'
            ink = DANGER if level == 0 else "#FFFFFF" if level <= 30 else BG
            battery.append(image(f"skyward_battery_{level}", 994, 18, 62, 36, conditions))
            battery.append(f'''\t\t\t<text color="{ink}">
{conditions}\t\t\t\t<font resource="font_battery"/>
\t\t\t\t<placement x="1022" y="31" placement="4"/>
\t\t\t\t<text>%tw_battery_level%</text>
\t\t\t</text>''')
        battery = "\n".join(battery)
        status = f'''
\t\t\t<text color="%text_color%">
\t\t\t\t<font resource="font_status"/>
\t\t\t\t<placement x="66" y="18"/>
\t\t\t\t<text>%tw_time%</text>
\t\t\t</text>
\t\t\t<text color="%text_color%">
\t\t\t\t<font resource="font_status"/>
\t\t\t\t<placement x="842" y="18"/>
\t\t\t\t<text>%tw_cpu_temp%°C</text>
\t\t\t</text>
\t\t\t<text color="%text_color%">
\t\t\t\t<font resource="font_status"/>
\t\t\t\t<placement x="922" y="18"/>
\t\t\t\t<text>%tw_active_slot%</text>
\t\t\t</text>
\t\t\t<image>
\t\t\t\t<condition var1="tw_is_decrypted" op="!=" var2="1"/>
\t\t\t\t<image resource="skyward_status_lock"/>
\t\t\t\t<placement x="958" y="20"/>
\t\t\t</image>
\t\t\t<image>
\t\t\t\t<condition var1="tw_is_decrypted" var2="1"/>
\t\t\t\t<image resource="skyward_status_unlock"/>
\t\t\t\t<placement x="958" y="20"/>
\t\t\t</image>
{battery}

'''
        return template[:start] + status + template[end:]

    page = replace_status(page)
    home = replace_status(home, True)
    about_page = page.replace('name="page"', 'name="about_page"', 1).replace(
        '\t\t\t<background color="%background_color%"/>',
        '\t\t\t<image>\n'
        '\t\t\t\t<image resource="skyward_about_bg"/>\n'
        '\t\t\t\t<placement x="0" y="0" w="%screen_width%" h="%screen_height%"/>\n'
        '\t\t\t</image>',
        1,
    ).replace(
        '\t\t\t\t<fill color="%background_color%"/>',
        '\t\t\t\t<fill color="%transparent%"/>',
        1,
    )
    xml = xml[:page_match.start()] + home + "\n" + about_page + "\n" + page + xml[page_match.end():]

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

    def style_keyboard(match):
        block = match.group(0)
        block = block.replace(f'<background color="{BG}"/>', f'<background color="{KEYBOARD_PANEL}"/>')
        block = block.replace(f'<key-alphanumeric color="{CARD}"', f'<key-alphanumeric color="{KEYBOARD_KEY}"')
        block = block.replace(f'<key-other color="{BUTTON}"', f'<key-other color="{KEYBOARD_SIDE}"')
        return block.replace(f'textcolor="{SUBTITLE}FF"', f'textcolor="{TEXT}"')

    return re.sub(r'\s*<keyboard>.*?</keyboard>', style_keyboard, xml, flags=re.S)


def style_card_backgrounds(xml):
    start = xml.index('<style name="input">')
    end = xml.index("</style>", start)
    block = xml[start:end].replace("%background_color%", BUTTON)
    xml = xml[:start] + block + xml[end:]
    for style in ("console", "terminal"):
        start = xml.index(f'<style name="{style}">')
        end = xml.index("</style>", start)
        block = xml[start:end].replace("%background_color%", "%card_color%")
        block = block.replace('<font resource="fixed"', '<font resource="font_compact"')
        xml = xml[:start] + block + xml[end:]
    for style in (
        "fileselector", "listbox", "scrolllist", "partitionlist", "partitionlist_storage",
        "advanced_listbox", "options_listbox",
    ):
        start = xml.index(f'<style name="{style}">')
        end = xml.index("</style>", start)
        block = xml[start:end].replace("%background_color%", "%transparent%")
        xml = xml[:start] + block + xml[end:]
    start = xml.index('<style name="partitionlist">')
    end = xml.index("</style>", start)
    block = xml[start:end].replace('<font resource="font_m"', '<font resource="font_compact"')
    xml = xml[:start] + block + xml[end:]
    start = xml.index('<style name="main_button">')
    end = xml.index("</style>", start)
    block = xml[start:end].replace('<font resource="font_l"', '<font resource="font_m"')
    xml = xml[:start] + block + xml[end:]
    start = xml.index('<style name="slidervalue">')
    end = xml.index("</style>", start)
    block = xml[start:end].replace(
        '<resource handle="handle"/>',
        '<resource handle="handle" background="skyward_value_track" foreground="skyward_value_fill"/>',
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

\t\t<style name="skyward_icon_list">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_compact" spacing="16" color="%text_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t</style>

\t\t<style name="settings_list">
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_compact" spacing="12" color="%text_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t</style>

\t\t<style name="mount_list">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%transparent%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<dimensions lineh="%slidervalue_lineh%" linepadding="%slidervalue_padding%" sliderw="%slidervalue_sliderw%" sliderh="%slidervalue_sliderh%"/>
\t\t\t<icon selected="skyward_mount_switch_true" unselected="skyward_mount_switch_false" placement="right"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_m" spacing="40" color="%text_color%" highlightcolor="%fileselector_highlight_font_color%"/>
\t\t\t<subfont resource="font_compact" color="%value_color%"/>
\t\t</style>

\t\t<style name="skyward_choice_clean">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_m" spacing="32" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t</style>

\t\t<style name="compact_listbox">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%transparent%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<icon selected="skyward_radio_true" unselected="skyward_radio_false" placement="right"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_compact" spacing="24" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t</style>

\t\t<style name="choice_listbox">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<icon selected="skyward_choice_true" unselected="skyward_choice_false" placement="right"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_m" spacing="32" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t</style>

\t\t<style name="skyward_search_input">
\t\t\t<background color="%search_color%"/>
\t\t\t<cursor color="%accent_color%" hasfocus="1" width="4"/>
\t\t\t<font resource="font_m" color="%text_color%"/>
\t\t</style>

\t\t<style name="skyward_search_results">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_m" spacing="70" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t\t<subfont resource="font_value" color="%value_color%"/>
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
\t\t\t<font resource="font_m" color="#FFFFFF"/>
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

\t\t<style name="skyward_wlan_primary">
\t\t\t<highlight color="%caps_highlight_color%"/>
\t\t\t<image resource="skyward_wlan_primary_half"/>
\t\t\t<font resource="font_m" color="#FFFFFF"/>
\t\t</style>

\t\t<style name="skyward_wlan_secondary">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<image resource="skyward_wlan_secondary_half"/>
\t\t\t<font resource="font_m" color="%accent_color%"/>
\t\t</style>

\t\t<style name="skyward_wlan_danger">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<image resource="skyward_wlan_danger_half"/>
\t\t\t<font resource="font_m" color="%text_fail_color%"/>
\t\t</style>

\t\t<style name="skyward_wlan_list">
\t\t\t<highlight color="%fileselector_highlight_color%"/>
\t\t\t<fastscroll linecolor="%transparent%" rectcolor="%accent_color%" w="%fastscroll_w%" linew="0" rectw="%fastscroll_rectw%" recth="%fastscroll_recth%"/>
\t\t\t<separator color="%transparent%" height="0"/>
\t\t\t<background color="%transparent%"/>
\t\t\t<font resource="font_m" color="%text_color%" highlightcolor="%accent_color%"/>
\t\t\t<wlanrow rowheight="125" subtitlefont="font_value" subtitlecolor="%value_color%" accentcolor="%accent_color%"/>
\t\t</style>

\t\t<style name="skyward_hit">
\t\t\t<highlight color="%highlight_color%"/>
\t\t\t<fill color="#00000000"/>
\t\t</style>

\t\t<style name="slider_skyward">
\t\t\t<placement x="%center_x%" y="%row23_y%"/>
\t\t\t<font resource="font_s" color="%accent_color%"/>
\t\t\t<resource base="skyward_confirm" used="skyward_confirm_used" touch="skyward_confirm_touch"/>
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
        text("Skyward", 78, 240, "text_l"),
        image("skyward_search_card", 36, 350, 1008, 96),
        hit(36, 350, 1008, 96, '\t\t\t\t<action function="page">skyward_search</action>'),
        image("skyward_search_icon", 64, 374),
        text("搜索功能与分区", 140, 373, "text_value"),
        image("skyward_list_card", 36, 480, 1008, 160),
        hit(36, 480, 1008, 160, '\t\t\t\t<action function="page">skyward_about</action>'),
        image("skyward_device_avatar", 75, 509),
        text("%tw_device_model%", 230, 505),
        text("%tw_device_codename% · %tw_version%", 230, 565, "text_value"),
        image("skyward_chevron", 964, 536),
        image("skyward_list_card", 36, 670, 1008, 110),
        hit(36, 670, 1008, 110, '\t\t\t\t<action function="page">wlan</action>'),
        image("skyward_wlan", 84, 683),
        row_text("{@wlan_btn=WLAN}", 230, 725),
        row_text("已连接", 920, 725, "text_value", 1, '\t\t\t\t<condition var1="tw_wlan_connected" var2="1"/>\n'),
        row_text("已关闭", 920, 725, "text_value", 1, '\t\t\t\t<condition var1="tw_wlan_connected" var2="0"/>\n'),
        image("skyward_chevron", 964, 701),
        image("skyward_list_card", 36, 810, 1008, 550),
    ]
    for index, key in enumerate(("install", "backup", "restore", "mount")):
        label, actions = by_key[key]
        parts.append(card_row(key, label, 810 + index * 110, actions, h=110))
    decrypted = '\t\t\t\t<condition var1="tw_is_decrypted" var2="1"/>\n'
    locked = '\t\t\t\t<condition var1="tw_is_decrypted" op="!=" var2="1"/>\n'
    parts.append(card_row("lock", "解密", 1250, '\t\t\t\t<action function="page">skyward_decrypted</action>', h=110, conditions=decrypted))
    parts.append(card_row("lock", "解密", 1250, '\t\t\t\t<action function="page">decrypt</action>', h=110, conditions=locked))
    parts.append(row_text("已解密", 920, 1305, "text_value", 1, decrypted))
    parts.append(row_text("未挂载", 920, 1305, "text_value", 1, locked))
    parts.append(image("skyward_list_card", 36, 1390, 1008, 440))
    for index, key in enumerate(("wipe", "advanced", "settings", "reboot")):
        label, actions = by_key[key]
        if key == "reboot":
            actions = actions.replace('<action function="page">reboot</action>',
                '<action function="set">tw_skyward_reboot_target=rb_system_btn</action>\n\t\t\t\t\t<action function="page">reboot</action>')
        parts.append(card_row(key, label, 1390 + index * 110, actions, h=110))
        if key == "reboot":
            parts.append(row_text("系统", 920, 1445 + index * 110, "text_value", 1))
    xml = xml[:start] + "\n\n".join(parts) + "\n" + xml[end:]
    return make_search_page(xml)


def make_search_page(xml):
    entries = (
        ("wlan", "WLAN", "主页", '<action function="page">wlan</action>'),
        ("install", "安装", "主页", '<actions><action function="queueclear"/><action function="page">install</action></actions>'),
        ("sideload", "ADB Sideload", "安装", '<action function="page">sideload</action>'),
        ("backup", "备份", "主页", '<action function="page">backup</action>'),
        ("restore", "恢复", "主页", '<action function="page">restore</action>'),
        ("mount", "挂载", "主页", '<action function="page">mount</action>'),
        ("decrypt", "解密", "主页", '<action function="page">decrypt</action>'),
        ("wipe", "清除数据", "主页", '<action function="page">wipe</action>'),
        ("advanced", "高级", "主页", '<action function="page">advanced</action>'),
        ("settings", "设置", "主页", '<action function="page">settings</action>'),
        ("reboot", "重启", "主页", '<action function="page">reboot</action>'),
        ("files", "文件管理", "高级", '<action function="page">filemanagerlist</action>'),
        ("terminal", "终端", "高级", '<action function="page">terminalcommand</action>'),
        ("filesystem", "文件系统", "高级", '<action function="page">selectfilesystem</action>'),
        ("logs", "日志", "高级", '<action function="page">copylog</action>'),
        ("theme", "主题中心", "高级", '<action function="page">theme_center</action>'),
        ("extension", "扩展功能", "高级", '<action function="page">extension</action>'),
        ("display", "显示与交互", "设置", '<action function="page">settings</action>'),
        ("brightness", "屏幕亮度", "设置", '<action function="page">settings</action>'),
        ("timeout", "息屏时间", "设置", '<action function="page">settings_timeout</action>'),
        ("language", "语言", "设置", '<action function="page">settings_language</action>'),
        ("timezone", "时区", "设置", '<action function="page">settings_timezone</action>'),
        ("specs", "全部参数与信息", "设置 > 关于本机", '<action function="page">skyward_specs</action>'),
    )
    items = []
    for key, label, place, action in entries:
        items.append(f'''\t\t\t\t<listitem name="{label}" subtitle="{place}">
\t\t\t\t\t<condition var1="tw_skyward_search_done" var2="1"/>
\t\t\t\t\t<condition var1="tw_search_{key}" var2="1"/>
\t\t\t\t\t{action}
\t\t\t\t</listitem>''')
    items.append('''\t\t\t\t<listitem name="未找到匹配功能" subtitle="换个关键词试试">
\t\t\t\t\t<condition var1="tw_skyward_search_done" var2="1"/>
\t\t\t\t\t<condition var1="tw_skyward_search_count" var2="0"/>
\t\t\t\t</listitem>''')
    empty = '\t\t\t\t<condition var1="tw_skyward_search" op="!=" var2=""/>\n'
    typed = '\t\t\t\t<condition var1="tw_skyward_search"/>\n'
    clear_actions = (
        '\t\t\t\t<action function="set">tw_skyward_search=</action>\n'
        '\t\t\t\t<action function="set">tw_skyward_search_done=0</action>\n'
        '\t\t\t\t<action function="set">tw_skyward_search_count=0</action>'
    )
    page = f'''\t\t<page name="skyward_search">
\t\t\t<template name="home"/>
\t\t\t<action>
\t\t\t\t<actions>
\t\t\t\t\t<action function="set">tw_skyward_search=</action>
\t\t\t\t\t<action function="set">tw_skyward_search_done=0</action>
\t\t\t\t\t<action function="set">tw_skyward_search_count=0</action>
\t\t\t\t</actions>
\t\t\t</action>
{image("skyward_search_field", 36, 150)}
{image("skyward_search_icon", 79, 174)}
\t\t\t<input style="skyward_search_input">
\t\t\t\t<placement x="160" y="158" w="750" h="80"/>
\t\t\t\t<text>%tw_skyward_search%</text>
\t\t\t\t<data name="tw_skyward_search"/>
\t\t\t\t<action function="skywardsearch"/>
\t\t\t</input>
{text("搜索功能与分区", 160, 173, "text_value", conditions=empty)}
{image("skyward_search_cancel", 954, 168)}
{hit(942, 150, 96, 96, clear_actions, typed)}
{hit(942, 150, 96, 96, chr(9) * 4 + '<action function="page">main2</action>', empty)}
{text("输入功能或分区名称，支持拼音全拼和首字母。", 86, 310, "text_value", conditions=empty)}
{text("例如输入 bf 可找到「备份」。", 86, 372, "text_value", conditions=empty)}
\t\t\t<listbox style="skyward_search_results">
\t\t\t\t<placement x="36" y="282" w="1008" h="994"/>
{chr(10).join(items)}
\t\t\t</listbox>
\t\t\t<template name="keyboardtemplate"/>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main2</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main2</action>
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
    _, _, overview = page_block(xml, "settings")
    more = overview.replace('name="settings"', 'name="settings_more"', 1)
    more = more.replace(text("设置", 78, 240, "text_l"), text("常规", 78, 240, "text_l"), 1)
    more = more.replace('<action function="page">main</action>', '<action function="page">settings</action>')
    xml = xml.replace(anchor, more + "\n\n" + anchor, 1)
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
    brightness = brightness.replace('{@screen_bright_slider=Brightness: %tw_brightness_pct%%}', '屏幕亮度')
    brightness = brightness.replace('<data ', '<data showcurr="0" ', 1)
    strength = strength.replace('{@button_vibration=Button Vibration:}', '振动强度')
    strength = strength.replace('<data ', '<data showcurr="0" ', 1)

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
    root_brightness = brightness.replace('x="72" y="440"', 'x="72" y="720"')
    root_strength = strength.replace('x="72" y="960"', 'x="72" y="1130"')
    root_timeouts = [item.replace('y="684"', 'y="922"') for item in timeout_values]
    light_selected = "" if DARK else image("skyward_theme_selected", 36, 330, 492, 220)
    dark_selected = image("skyward_theme_selected", 552, 330, 492, 220) if DARK else ""
    light_caption = "text_m" if DARK else "text_m_accent"
    dark_caption = "text_m_accent" if DARK else "text_m"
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
    settings = f'''\t\t<page name="settings">
\t\t\t<template name="page"/>
{text("设置", 78, 200, "text_l")}
{image("skyward_theme_light", 36, 330, 492, 220)}
{image("skyward_theme_dark", 552, 330, 492, 220)}
{light_selected}
{dark_selected}
{hit(36, 330, 492, 270, chr(9) * 4 + '<action function="themectl">skyward.zip</action>')}
{hit(552, 330, 492, 270, chr(9) * 4 + '<action function="themectl">skyward_dark.zip</action>')}
{text("浅色模式", 282, 575, light_caption, 4)}
{text("深色模式", 798, 575, dark_caption, 4)}
{text("亮度", 86, 640, "text_section")}
{image("skyward_list_card", 36, 690, 1008, 310)}
{root_brightness}
{hit(36, 900, 1008, 100, chr(9) * 4 + '<action function="page">settings_timeout</action>')}
{row_text("息屏时间", 96, 950)}
{chr(10).join(root_timeouts)}
{image("skyward_chevron", 964, 926)}
{text("振动", 86, 1050, "text_section")}
{image("skyward_list_card", 36, 1100, 1008, 280)}
{root_strength}
{switch_row("触摸振动", 1260, "tw_button_vibrate", 0, 60)}
{text("通用", 86, 1440, "text_section")}
{image("skyward_list_card", 36, 1490, 1008, 375)}
{card_row("globe", "语言", 1490, chr(9) * 4 + '<action function="page">settings_language</action>')}
{card_row("clock", "时区", 1615, chr(9) * 4 + '<action function="page">settings_timezone</action>')}
{card_row("gear", "常规", 1740, chr(9) * 4 + '<action function="page">settings_more</action>')}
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
    timeout_choices = []
    for seconds, label in ((15, "15 秒"), (30, "30 秒"), (60, "1 分钟"),
                           (120, "2 分钟"), (300, "5 分钟"), (600, "10 分钟"), (0, "永不")):
        timeout_choices.append(f'''\t\t\t\t<listitem name="{label}">{seconds}
\t\t\t\t\t<actions>
\t\t\t\t\t\t<action function="set">tw_screen_timeout_secs={seconds}</action>
\t\t\t\t\t\t<action function="page">settings</action>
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
\t\t\t\t<action function="page">settings</action>
\t\t\t</action>
\t\t</page>

'''
    xml = xml.replace('\t\t<page name="settings">', display + timeout_page + '\t\t<page name="settings">', 1)
    xml = replace_page(xml, "settings", settings)

    zone_rows = [image("skyward_list_card", 36, 400, 1008, 1080)]
    for index, (label, cities, zone, dst) in enumerate(zones):
        selected = f'\t\t\t\t<condition var1="tw_time_zone_guisel" var2="{zone}"/>\n'
        unselected = f'\t\t\t\t<condition var1="tw_time_zone_guisel" op="!=" var2="{zone}"/>\n'
        actions = (
            f'\t\t\t\t<action function="set">tw_time_zone_guisel={zone}</action>\n'
            '\t\t\t\t<action function="set">tw_time_zone_guioffset=0</action>\n'
            f'\t\t\t\t<action function="set">tw_time_zone_guidst={dst}</action>\n'
            '\t\t\t\t<action function="setguitimezone"/>'
        )
        y = 400 + index * 120
        zone_rows.append(hit(36, y, 1008, 120, actions))
        zone_rows.append(text(label, 86, y + 20))
        zone_rows.append(text(cities, 86, y + 72, "text_value"))
        zone_rows.append(image("skyward_choice_true", 964, y + 36, conditions=selected))
        zone_rows.append(image("skyward_choice_false", 964, y + 36, conditions=unselected))
    timezone_page = f'''\t\t<page name="settings_timezone">
\t\t\t<template name="page"/>
\t\t\t<action>
\t\t\t\t<condition var1="tw_time_zone_guisel" var2="TAIST-8;TAIDT"/>
\t\t\t\t<action function="set">tw_time_zone_guisel=TAIST-8;CN</action>
\t\t\t</action>
{text("时区", 78, 240, "text_l")}
{chr(10).join(zone_rows)}
{text("状态栏和各页面中的时间按所选时区显示。", 86, 1520, "text_value")}
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">settings</action>
\t\t\t</action>
\t\t</page>'''
    return replace_page(xml, "settings_timezone", timezone_page)


def make_mount_page(xml):
    _, _, page = page_block(xml, "mount")
    page = re.sub(
        r'\t\t\t<text style="text_value">\n'
        r'\t\t\t\t<placement x="86" y="345"/>\n'
        r'\t\t\t\t<text>\{@storage_hdr=.*?\}</text>\n'
        r'\t\t\t</text>',
        text("分区", 86, 340, "text_section"),
        page,
        count=1,
    )
    match = re.search(r'\t\t\t<partitionlist>.*?\t\t\t</partitionlist>', page, re.S)
    assert match
    partitionlist = match.group(0).replace('<partitionlist>', '<partitionlist style="mount_list">', 1)
    partitionlist = re.sub(r'h="720"', 'h="840"', partitionlist)
    partitionlist = re.sub(r'\n\t\t\t\t<text>\{@mount_sel_part=.*?\}</text>', '', partitionlist)
    page = page[:match.start()] + partitionlist + page[match.end():]
    page = re.sub(r'\t\t\t<button(?! style="checkbox")[^>]*>.*?\t\t\t</button>\n?', '', page, flags=re.S)

    def toggle(label, subtitle, y, variable, on_actions, off_actions, extra=""):
        enabled = extra + f'\t\t\t\t<condition var1="{variable}" op="!=" var2="0"/>\n'
        disabled = extra + f'\t\t\t\t<condition var1="{variable}" var2="0"/>\n'
        return "\n\n".join((
            hit(36, y, 1008, 110, off_actions, enabled),
            hit(36, y, 1008, 110, on_actions, disabled),
            text(label, 96, y + 15),
            text(subtitle, 96, y + 67, "text_value"),
            image("skyward_mount_switch_true", 908, y + 23, conditions=enabled),
            image("skyward_mount_switch_false", 908, y + 23, conditions=disabled),
        ))

    usb_available = '\t\t\t\t<condition var1="tw_has_usb_storage" var2="1"/>\n'
    mtp_available = '\t\t\t\t<condition var1="tw_has_mtp" var2="1"/>\n'
    operations = [text("存储与连接", 86, 1290, "text_section"),
                  image("skyward_list_card", 36, 1340, 1008, 370)]
    operations.append(toggle(
        "USB 存储空间", "挂载到电脑", 1340, "tw_skyward_usb_storage",
        '\t\t\t\t<action function="page">usb_mount</action>',
        '\t\t\t\t<action function="page">usb_umount</action>', usb_available))
    storage_actions = ('\t\t\t\t<action function="set">tw_back=mount</action>\n'
                       '\t\t\t\t<action function="overlay">select_storage</action>')
    operations.extend((
        hit(36, 1450, 1008, 110, storage_actions),
        text("存储位置", 96, 1465),
        text("%tw_storage_display_name%", 96, 1517, "text_value"),
        image("skyward_chevron", 964, 1481),
    ))
    operations.append(toggle(
        "MTP 模式", "通过 MTP 访问内部存储", 1560, "tw_mtp_enabled",
        '\t\t\t\t<action function="startmtp"/>',
        '\t\t\t\t<action function="stopmtp"/>', mtp_available))
    anchor = '\t\t\t<button style="checkbox">'
    page = page.replace(anchor, "\n\n".join(operations) + "\n\n" + anchor, 1)
    page = page.replace('y="1160"', 'y="1700"')
    xml = replace_page(xml, "mount", page)

    _, _, usb_mount = page_block(xml, "usb_mount")
    usb_mount = usb_mount.replace(
        '<action function="mount">usb</action>',
        '<action function="mount">usb</action>\n\t\t\t\t<action function="set">tw_skyward_usb_storage=1</action>',
    )
    xml = replace_page(xml, "usb_mount", usb_mount)
    _, _, usb_umount = page_block(xml, "usb_umount")
    usb_umount = usb_umount.replace(
        '<action function="unmount">usb</action>',
        '<action function="unmount">usb</action>\n\t\t\t\t<action function="set">tw_skyward_usb_storage=0</action>',
    )
    return replace_page(xml, "usb_umount", usb_umount)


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
    icons = ("log", "usb", "terminal", "folder", "gear", "layers")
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
            if target == "wlan":
                label = "主题中心"
                actions = actions.replace(">wlan<", ">theme_center<")
            parts.append(card_row(icon, label, 400 + index * 125, actions, conditions=conditions))
    parts.append(card_row("more", "更多功能", 1150,
                          '\t\t\t\t<action function="page">advanced_more</action>'))
    title_end = page.index("\t\t\t</text>") + len("\t\t\t</text>")
    page = page[:title_end] + "\n\n" + "\n\n".join(parts) + page[title_end:]
    xml = replace_page(xml, "advanced", page)
    more_items = [item for item in re.findall(r'\t\t\t\t<listitem .*?\t\t\t\t</listitem>', more_list, re.S)
                  if '<listitem name="主题中心">' not in item]
    more_rows = []
    used_icons = set()
    for item in more_items:
        label = re.search(r'<listitem name="([^"]+)"', item).group(1)
        wrapped = re.search(r'\t\t\t\t\t<actions>.*?\t\t\t\t\t</actions>', item, re.S)
        actions = wrapped.group(0) if wrapped else "\n".join(re.findall(r'\t\t\t\t\t<action[^>]*>.*', item))
        icon = action_icon(label, actions)
        if icon in used_icons:
            icon = next(name for name in ICON_NAMES if name not in used_icons)
        used_icons.add(icon)
        more_rows.append(item.replace(">", f' icon="skyward_{icon}">', 1))
    more_content = f'''\t\t\t<listbox style="skyward_icon_list">
\t\t\t\t<placement x="36" y="400" w="1008" h="1350"/>
{chr(10).join(more_rows)}
\t\t\t</listbox>'''
    more_page = f'''\t\t<page name="advanced_more">
\t\t\t<template name="page"/>
{text("更多功能", 78, 240, "text_l")}
{text("高级工具与系统选项", 86, 345, "text_value")}
{more_content}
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
    by_key = {re.search(r'\{@([^=]+)=', item).group(1): item for item in items}
    slot_text = re.search(r'\t\t\t<text style="text_m">.*?current_boot_slot.*?\t\t\t</text>', page, re.S).group(0)
    slot_text = slot_text.replace('style="text_m"', 'style="text_value"', 1)
    slot_text = re.sub(r'<placement[^>]+/>', '<placement x="86" y="400"/>', slot_text, count=1)
    slot_buttons = re.findall(r'\t\t\t<button style="main_button">.*?\t\t\t</button>', page, re.S)
    assert len(slot_buttons) == 2
    for index, button in enumerate(slot_buttons):
        slot_buttons[index] = button.replace('style="main_button"', 'style="miuix_compact_button"', 1)
        slot_buttons[index] = re.sub(r'<placement[^>]+/>', f'<placement x="{36 if index == 0 else 552}" y="500" w="492" h="120"/>', slot_buttons[index], count=1)
    navigation = '''\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>'''
    order = ("rb_system_btn", "rb_recovery_btn", "fastboot_button", "rb_bootloader_btn",
             "rb_edl_btn", "rb_poweroff_btn")
    targets = [key for key in order if key in by_key]
    subtitles = {"fastboot_button": "用户空间 fastbootd", "rb_edl_btn": "高通紧急下载模式"}
    card_height = sum(150 if key in subtitles else 110 for key in targets)
    slot_y = 500 + card_height
    slider_y = slot_y + 270
    rows = [image("skyward_list_card", 36, 400, 1008, card_height)]
    sliders = []
    y = 400
    for key in targets:
        item = by_key[key]
        actions = re.search(r'\t\t\t\t\t<actions>.*?\t\t\t\t\t</actions>', item, re.S).group(0)
        condition = re.search(r'\t\t\t\t\t<condition[^>]+/>\n', item)
        conditions = condition.group(0) if condition else ""
        label = re.search(r'<listitem name="([^"]+)"', item).group(1)
        if key == "rb_recovery_btn":
            label = "恢复模式"
        subtitle = subtitles.get(key)
        row_height = 150 if subtitle else 110
        select = f'\t\t\t\t<action function="set">tw_skyward_reboot_target={key}</action>'
        selected = conditions + f'\t\t\t\t<condition var1="tw_skyward_reboot_target" var2="{key}"/>\n'
        unselected = conditions + f'\t\t\t\t<condition var1="tw_skyward_reboot_target" op="!=" var2="{key}"/>\n'
        rows.append(hit(36, y, 1008, row_height, select, conditions))
        if subtitle:
            rows.append(row_text(label, 96, y + 50))
            rows.append(row_text(subtitle, 96, y + 105, "text_value"))
        else:
            rows.append(row_text(label, 96, y + row_height // 2))
        check_y = y + (row_height - 48) // 2
        rows.append(image("skyward_choice_true", 964, check_y, conditions=selected))
        rows.append(image("skyward_choice_false", 964, check_y, conditions=unselected))
        sliders.append(f'''\t\t\t<slider style="slider_skyward">
{selected}\t\t\t\t<placement x="72" y="{slider_y}" w="936" placement="0"/>
\t\t\t\t<text>滑动以重启</text>
{actions}
\t\t\t</slider>''')
        y += row_height
    rows.extend((
        text("槽位", 86, slot_y - 55, "text_section"),
        image("skyward_list_card", 36, slot_y, 1008, 110),
        hit(36, slot_y, 1008, 110, '\t\t\t\t<action function="page">reboot_slots</action>'),
        row_text("下次启动", 96, slot_y + 55),
        row_text("%tw_active_slot%（当前）", 920, slot_y + 55, "text_value", 1),
        image("skyward_chevron", 964, slot_y + 31),
    ))
    reboot_page = f'''\t\t<page name="reboot">
\t\t\t<template name="page"/>
\t\t\t<action>
\t\t\t\t<action function="set">tw_skyward_reboot_target=rb_system_btn</action>
\t\t\t</action>
{text("重启", 78, 240, "text_l")}
{text("重启到", 86, 340, "text_section")}
{chr(10).join(rows)}
{chr(10).join(sliders)}
{navigation}
\t\t</page>

'''
    poweroff_page = f'''\t\t<page name="reboot_poweroff">
\t\t\t<template name="page"/>
{text("关机", 78, 240, "text_l")}
\t\t\t<listbox style="choice_listbox">
\t\t\t\t<placement x="36" y="400" w="1008" h="110"/>
{by_key["rb_poweroff_btn"]}
\t\t\t</listbox>
{text("设备将关闭电源，请确认当前没有正在执行的操作。", 86, 560, "text_value")}
{navigation}
\t\t</page>

'''
    slots_page = f'''\t\t<page name="reboot_slots">
\t\t\t<template name="page"/>
{text("启动槽位", 78, 240, "text_l")}
{text("下次启动", 86, 340, "text_section")}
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
    for index, (button, icon) in enumerate(zip(buttons, ("theme_stock", "theme_keqing", "theme_skyward"))):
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

    title_color = "#E2C6F0" if DARK else "#A05AA8"

    def about_text(value, x, y, font="font_s", color="%text_color%", placement=None, conditions=""):
        align = f' placement="{placement}"' if placement is not None else ""
        return f'''\t\t\t<text color="{color}">
{conditions}\t\t\t\t<font resource="{font}"/>
\t\t\t\t<placement x="{x}" y="{y}"{align}/>
\t\t\t\t<text>{value}</text>
\t\t\t</text>'''

    def fact(label, value, y, target=None, h=110):
        parts = []
        if target:
            parts.append(hit(36, y, 1008, h, f'\t\t\t\t<action function="page">{target}</action>'))
        text_y = y + (h - 60) // 2
        parts.extend((
            about_text(label, 96, text_y),
            about_text(value, 950, text_y, "font_value", "%value_color%", 1),
        ))
        if target:
            parts.append(image("skyward_chevron", 964, y + (h - 48) // 2))
        return "\n\n".join(parts)

    def link(label, y, target):
        return "\n\n".join((
            hit(36, y, 1008, 90, f'\t\t\t\t<action function="page">{target}</action>'),
            about_text(label, 96, y + 15),
            image("skyward_chevron", 964, y + 21),
        ))

    def spec(value, label, y):
        return "\n\n".join((
            about_text(value, 96, y),
            about_text(label, 96, y + 45, "font_value", "%subtitle_color%"),
        ))

    page = f'''\t\t<page name="skyward_about">
\t\t\t<template name="about_page"/>
{about_text("Skyward", 540, 400, "font_l", title_color, 5)}
{image("skyward_list_card", 36, 760, 1008, 360)}
{fact("设备型号", "%tw_device_model%", 760, h=90)}
{fact("存储空间", "%tw_device_storage%", 850, h=90)}
{fact("OS 版本", "%tw_device_os_version%", 940, h=90)}
{fact("Android 版本", "%tw_device_android%", 1030, h=90)}
{image("skyward_list_card", 36, 1140, 1008, 460)}
{about_text("%tw_device_model%", 96, 1170, "font_m")}
{spec("%tw_device_processor%", "处理器", 1250)}
{spec("%tw_device_ram%", "运行内存", 1370)}
{spec("%tw_device_resolution%", "分辨率", 1490)}
{image("skyward_list_card", 36, 1620, 1008, 180)}
{link("全部参数与信息", 1620, "skyward_specs")}
{link("日志", 1710, "copylog")}
{about_text("TWRP 功能由 TeamWin 与设备树补丁提供", 96, 1840, "font_value", "%subtitle_color%")}
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main2</action>
\t\t\t</action>
\t\t</page>

'''
    def spec_item(icon, label, value, x, y, conditions=""):
        return "\n\n".join((
            image(f"skyward_spec_{icon}", x, y, 64, 64),
            about_text(label, x + 86, y + 2, "font_value", "%subtitle_color%"),
            about_text(value, x + 86, y + 52, conditions=conditions),
        ))

    grid_items = []
    grid_rows = (
        (("phone", "设备型号", "%tw_device_model%"), ("ram", "运行内存", "%tw_device_ram%")),
        (("chip", "处理器", "%tw_device_processor%"), ("codename", "设备代号", "%tw_device_codename%")),
        (("resolution", "分辨率", "%tw_device_resolution%"), ("storage", "存储容量", "%tw_device_storage%")),
        (("slot", "当前槽位", "%tw_active_slot%"), ("data", "data 分区", "已解密")),
    )
    for row, (left, right) in enumerate(grid_rows):
        y = 390 + row * 150
        grid_items.append(spec_item(*left, 84, y))
        conditions = ""
        if right[0] == "data":
            conditions = '\t\t\t\t<condition var1="tw_is_decrypted" var2="1"/>\n'
            grid_items.append(spec_item("data", "data 分区", "未解密", 580, y,
                                        '\t\t\t\t<condition var1="tw_is_decrypted" op="!=" var2="1"/>\n'))
        grid_items.append(spec_item(*right, 580, y, conditions))

    def version_card(label, value, y):
        return "\n\n".join((
            image("skyward_list_card", 36, y, 1008, 120),
            about_text(label, 84, y + 18),
            about_text(value, 84, y + 65, "font_value", "%value_color%"),
        ))

    specs = f'''\t\t<page name="skyward_specs">
\t\t\t<template name="about_page"/>
{about_text("全部参数与信息", 78, 240, "font_m", "%text_color%")}
{image("skyward_list_card", 36, 360, 1008, 640)}
{chr(10).join(grid_items)}
{version_card("OS 版本", "%tw_device_os_version%", 1020)}
{version_card("Android 版本", "%tw_device_android% | Android 安全更新：%tw_device_security_patch%", 1160)}
{image("skyward_list_card", 36, 1300, 1008, 270)}
{about_text("Recovery 版本", 84, 1318)}
{about_text("%tw_version%", 84, 1362, "font_compact", "%value_color%")}
{about_text("内核版本", 84, 1418)}
{about_text("%tw_device_kernel_short%", 84, 1458, "font_s", "%value_color%")}
{about_text("%tw_device_kernel_build%", 84, 1505, "font_compact", "%value_color%")}
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">skyward_about</action>
\t\t\t</action>
\t\t</page>

'''
    decrypted = f'''\t\t<page name="skyward_decrypted">
\t\t\t<template name="page"/>
{text("解密", 78, 240, "text_l")}
{image("skyward_lock", 498, 500)}
{text("data 分区已解密", 540, 640, "text_m", 5)}
{text("你可以在「文件管理」中查看本机文件", 540, 710, "text_value", 5)}
\t\t\t<button style="miuix_primary_button">
\t\t\t\t<placement x="36" y="950" w="1008" h="120"/>
\t\t\t\t<text>完成</text>
\t\t\t\t<action function="page">main2</action>
\t\t\t</button>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main2</action>
\t\t\t</action>
\t\t</page>

'''
    anchor = '\t\t<page name="advanced">'
    assert anchor in xml
    return xml.replace(anchor, page + specs + decrypted + anchor, 1)


def polish_folder_input_page(xml):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)
    page = next(page for page in root.findall(".//page") if page.get("name") == "changeTwrpFolder")
    page.insert(1, ET.fromstring(image("skyward_about_bg", 0, 110, 1080, 1810)))
    page.insert(2, ET.fromstring(hit(0, 110, 180, 150, '\t\t\t\t<action function="page">advanced</action>')))
    page.insert(3, ET.fromstring(image("skyward_back", 66, 156)))
    heading_color = "#FFFFFF" if DARK else "%text_color%"
    subheading_color = "#FFFFFFCC" if DARK else "%subtitle_color%"
    for node in page.findall("text"):
        value = node.findtext("text") or ""
        if "advanced_hdr" in value:
            node.set("color", heading_color)
        elif "change_twrp_folder_btn" in value:
            node.set("color", subheading_color)
        elif "{@name=" in value:
            node.find("placement").attrib.update({"x": "96", "y": "440"})
        elif "tw_folder_exists" in value:
            node.find("placement").attrib.update({"x": "96", "y": "650"})
    for node in page.findall("image"):
        resource = node.find("image")
        if resource is not None and resource.get("resource") == "skyward_list_card":
            node.find("placement").attrib.update({"x": "36", "y": "400", "w": "1008", "h": "300"})
    for node in page.findall("input"):
        node.find("placement").attrib.update({"x": "96", "y": "520", "w": "888", "h": "100"})
    for node in page.findall("fill"):
        node.find("placement").attrib.update({"x": "96", "y": "620", "w": "888", "h": "2", "placement": "1"})
    buttons = page.findall("button")
    if buttons:
        buttons[0].find("placement").attrib.update({"x": "36", "y": "760", "w": "1008", "h": "120"})
    if len(buttons) > 1:
        buttons[1].find("placement").attrib.update({"x": "36", "y": "900", "w": "1008", "h": "120"})
    ET.indent(root, space="\t")
    return ET.tostring(root, encoding="unicode").replace(" />", "/>")


def add_card_backgrounds(xml):
    pattern = re.compile(
        r'(?P<indent>\t+)<(?P<tag>listbox|fileselector|partitionlist|scrolllist|wlanlist)(?P<attrs>[^>]*)>\n'
        r'(?P<placement>\t+<placement[^>]+/>)'
    )

    def add(match):
        indent = match.group("indent")
        placement = match.group("placement")
        condition = (f'{indent}\t<condition var1="tw_skyward_search_done" var2="1"/>\n'
                     if 'style="skyward_search_results"' in match.group("attrs") else "")
        return (f'{indent}<image>\n{condition}{indent}\t<image resource="skyward_list_card"/>\n'
                f'{placement}\n{indent}</image>\n{match.group(0)}')

    return pattern.sub(add, xml)


def action_icon(label, actions):
    value = (label + " " + actions).lower()
    for key, icon in (
        ("disableavb2", "avb"), ("decrypt_users", "users"), ("partsd", "partition"),
        ("fixcontext", "fix_context"), ("injecttwrp", "inject"),
        ("install_twrp_ramdisk", "ramdisk"), ("reflash_twrp", "flash_current"),
        ("install_kernel", "kernel"), ("fix_recovery_loop", "bootloop"),
        ("installapp", "install_app"), ("uninstall_twrp", "uninstall_app"),
        ("unmap_super", "unmap"), ("merges_snapshots", "merge"),
    ):
        if key in value:
            return icon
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
    used_icons = set()
    for row_index, placement in enumerate(ordered):
        group = [b for b in buttons if re.search(r'\t\t\t\t<placement[^>]+/>', b).group(0) == placement]
        for button in group:
            label, actions, conditions = button_data(button)
            icon = action_icon(label, actions)
            if icon in used_icons:
                icon = next(name for name in ICON_NAMES if name not in used_icons)
            used_icons.add(icon)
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
            place(title, 78, 200 if page.attrib["name"] in ("skyward_search", "settings") else 240)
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
                target.text = "settings"

    page = pages["settings_more"]
    for node in list(page):
        target = node.find(".//action[@function='page']")
        is_display_link = target is not None and target.text == "settings_display"
        node_placement = node.find("placement")
        is_display_card = node_placement is not None and node_placement.get("y") in {"870", "890", "897", "908"}
        is_display_heading = node.tag == "text" and node.findtext("text") == "个性化"
        if is_display_link or is_display_card or is_display_heading:
            page.remove(node)
    template = page.find("template")
    navigation = page.findall("action")
    all_items = []
    restore = None
    for group_name in ("settings_general", "settings_install", "settings_backup"):
        all_items.extend(pages[group_name].findall("listbox/listitem"))
    for button in page.findall("button"):
        if "restore_defaults" in (button.findtext("text") or ""):
            restore = button
    page.clear()
    page.set("name", "settings_more")
    page.append(template)
    page.append(ET.fromstring(text("常规", 78, 240, "text_l")))
    expanded = ET.Element("listbox", {"style": "settings_list"})
    ET.SubElement(expanded, "placement", {"x": "36", "y": "400", "w": "1008", "h": "1200"})
    ET.SubElement(expanded, "icon", {"selected": "miuix_switch_true", "unselected": "miuix_switch_false", "placement": "right"})
    for item in all_items:
        expanded.append(item)
    page.append(expanded)
    if restore is not None:
        restore.set("style", "miuix_compact_button")
        place(restore, 294, 1660, 492, 120, 0)
        page.append(restore)
    for action in navigation:
        page.append(action)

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
    if language_icon is None:
        language_icon = ET.SubElement(language_list, "icon")
    language_icon.set("selected", "skyward_radio_true")
    language_icon.set("unselected", "skyward_radio_false")
    language_icon.set("placement", "right")
    button_grid(pages["settings"], 1100, full=True)
    button_grid(pages["settings_language"], 1660, full=True)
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
            place(button, 36, 1280, 1008, 120, 0)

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
    log.find("font").set("color", TEXT)
    log.find("font").set("resource", "font_compact")
    log.find("color").set("foreground", TEXT)
    log.find("color").set("background", CARD)
    ET.SubElement(log, "background", {"color": CARD})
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
    place(partition_list, 36, 860, 1008, 600)
    button_grid(page, 1510)
    for button in action_buttons(page):
        button.set("style", "miuix_compact_button")
        placement(button).set("h", "120")

    page = pages["backup_options"]
    for index, checkbox in enumerate(direct(page, "checkbox")):
        place(checkbox, 72, 560 + index * 125, 936, 100)
    for node in direct(page, "text"):
        if "current_boot_slot" in (node.findtext("text") or ""):
            place(node, 86, 990)
    button_grid(page, 1160)
    for button in action_buttons(page):
        button.set("style", "miuix_compact_button")
        placement(button).set("h", "120")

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


def redesign_backup_page(xml):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)
    parent = root.find("pages")
    old = next(page for page in parent.findall("page") if page.attrib["name"] == "backup")
    page = ET.Element("page", {"name": "backup"})
    page.append(old.find("template"))
    page.append(ET.fromstring(text("备份", 78, 240, "text_l")))
    page.append(ET.fromstring(text("备份内容", 86, 340, "text_section")))
    partition_list = old.find("partitionlist")
    partition_list.find("placement").attrib.update({"x": "36", "y": "400", "w": "1008", "h": "1000"})
    page.append(partition_list)
    storage = next(node for node in old.findall("button") if "select_storage_btn" in (node.findtext("text") or ""))
    storage.set("style", "miuix_compact_button")
    storage.find("placement").attrib.update({"x": "36", "y": "1450", "w": "492", "h": "120"})
    page.append(storage)
    options = ET.fromstring('''<button style="miuix_compact_button">
\t\t\t<placement x="552" y="1450" w="492" h="120"/>
\t\t\t<text>备份选项</text>
\t\t\t<action function="page">backup_options</action>
\t\t</button>''')
    page.append(options)
    page.append(ET.fromstring(text("备份将保存在所选存储的 TWRP/BACKUPS 文件夹中。", 86, 1610, "text_value")))
    slider = old.find("slider")
    slider_placement = slider.find("placement")
    if slider_placement is None:
        slider_placement = ET.SubElement(slider, "placement")
    slider_placement.attrib.update({"x": "72", "y": "1720", "w": "936", "placement": "0"})
    page.append(slider)
    for action in old.findall("action"):
        page.append(action)
    index = list(parent).index(old)
    parent.remove(old)
    parent.insert(index, page)
    for name in ("backup_options", "backupname2", "backupencryption", "backupencryption2"):
        secondary = next(item for item in parent.findall("page") if item.attrib["name"] == name)
        for node in list(secondary):
            if node.tag == "template" and node.attrib.get("name") == "tabs_backup":
                secondary.remove(node)
            elif node.tag == "button" and node.attrib.get("style") == "tab":
                secondary.remove(node)
    options_page = next(item for item in parent.findall("page") if item.attrib["name"] == "backup_options")
    title = next(node for node in options_page.findall("text") if node.attrib.get("style") == "text_l")
    title.find("text").text = "备份选项"
    for node in list(options_page):
        resource = node.find("image")
        if node.tag == "image" and resource is not None and resource.attrib.get("resource") == "skyward_list_card":
            options_page.remove(node)
    checkboxes = options_page.findall("checkbox")
    if checkboxes:
        options_page.insert(list(options_page).index(checkboxes[0]), ET.fromstring(image("skyward_list_card", 36, 400, 1008, 450)))
    for index, checkbox in enumerate(checkboxes):
        checkbox.find("placement").attrib.update({"y": str(400 + index * 125)})
    for node in options_page.findall("text"):
        if "current_boot_slot" in (node.findtext("text") or ""):
            node.find("placement").attrib.update({"y": "850"})
    for index, button in enumerate(node for node in options_page.findall("button") if "slot" in (node.findtext("text") or "")):
        button.find("placement").attrib.update({"y": "1000"})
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


def wcond(var, val="1", op=None):
    extra = f' op="{op}"' if op else ""
    return f'\t\t\t\t<condition var1="{var}"{extra} var2="{val}"/>\n'


def put_page(xml, name, page):
    if f'\t\t<page name="{name}">' in xml:
        return replace_page(xml, name, page)
    idx = xml.rindex("\t</pages>")
    return xml[:idx] + page + "\n" + xml[idx:]


def make_skyward_wlan_pages(xml):
    cond_on = wcond("tw_wlan_enabled", "1")
    cond_off = wcond("tw_wlan_enabled", "0")
    cond_joined = wcond("tw_wlan_joined", "1")

    wlan = ['\t\t<page name="wlan">',
            '\t\t\t<template name="page"/>',
            '\t\t\t<action>\n\t\t\t\t<action function="wlanrefresh"/>\n\t\t\t</action>',
            '\t\t\t<text style="text_l">\n\t\t\t\t<placement x="78" y="240"/>\n\t\t\t\t<text>{@wlan_btn=WLAN}</text>\n\t\t\t</text>',
            '\t\t\t<text style="text_value">\n\t\t\t\t<placement x="86" y="345"/>\n\t\t\t\t<text>%tw_wlan_summary%</text>\n\t\t\t</text>',
            image("skyward_list_card", 36, 410, 1008, 125),
            hit(36, 410, 1008, 125, '\t\t\t\t<action function="wlantoggle"/>'),
            row_text("WLAN", 96, 472),
            image("miuix_switch_true", 849, 430, conditions=cond_on),
            image("miuix_switch_false", 849, 430, conditions=cond_off),
            text("开启后，可在 Recovery 中使用 Wi-Fi 下载、更新与联网功能。",
                 86, 555, "text_value", conditions=cond_off),
            text("%tw_wlan_notice%", 86, 555, "text_value",
                 conditions=wcond("tw_wlan_notice", "") + wcond("tw_wlan_joined", "0")),
            image("skyward_wlan_joined_card", 36, 555, 1008, 145, conditions=cond_joined),
            hit(36, 555, 1008, 145,
                '\t\t\t\t<action function="wlanjoineddetails"/>\n'
                '\t\t\t\t<action function="page">wlan_network</action>',
                conditions=cond_joined),
            ]
    for level in range(4):
        wlan.append(image(f"skyward_wlan_fan_lit_{level}", 80, 588,
                          conditions=cond_joined + wcond("tw_wlan_signal_level", str(level))))
    wlan.extend([
        text("%tw_wlan_joined_ssid%", 200, 562, "text_wlan_on_accent", conditions=cond_joined),
        text("%tw_wlan_joined_status%", 200, 634, "text_wlan_on_accent_sub", conditions=cond_joined),
        image("skyward_wlan_lock_lit", 866, 609,
              conditions=cond_joined + wcond("tw_wlan_joined_locked", "1")),
        image("skyward_wlan_round_lit", 932, 595, conditions=cond_joined),
        text("选择附近的网络", 86, 738, "text_section", conditions=cond_on),
        text("刷新", 996, 742, "text_wlan_accent", placement="1", conditions=cond_on),
        hit(888, 726, 120, 88, '\t\t\t\t<action function="wlanscan"/>', conditions=cond_on),
        image("skyward_list_card", 36, 800, 1008, 960, conditions=cond_on),
        text("未发现附近的网络，点击右上角「刷新」重试", 86, 1010, "text_value",
             conditions=cond_on + wcond("tw_wlan_nearby_count", "0") + wcond("tw_wlan_joined", "0")),
    ])

    def select_action(conditions, actions):
        cond_body = "".join(f"\t\t\t\t\t\t{c}\n" for c in conditions)
        act_body = "\n".join(f'\t\t\t\t\t\t<action function="{fn}">{arg}</action>' if arg is not None
                             else f'\t\t\t\t\t\t<action function="{fn}"/>' for fn, arg in actions)
        return (f'\t\t\t\t<action role="select">\n'
                f'\t\t\t\t\t<conditions>\n{cond_body}\t\t\t\t\t</conditions>\n'
                f'\t\t\t\t\t<actions>\n{act_body}\n\t\t\t\t\t</actions>\n'
                f'\t\t\t\t</action>')

    # Conditions need to be plain strings without leading tabs inside <conditions>
    def select_actions(cond_list, action_list):
        lines = ['\t\t\t\t<action role="select">', '\t\t\t\t\t<conditions>']
        for var, val in cond_list:
            lines.append(f'\t\t\t\t\t\t<condition var1="{var}" var2="{val}"/>')
        lines.append('\t\t\t\t\t</conditions>')
        lines.append('\t\t\t\t\t<actions>')
        for fn, arg in action_list:
            if arg is None:
                lines.append(f'\t\t\t\t\t\t<action function="{fn}"/>')
            else:
                lines.append(f'\t\t\t\t\t\t<action function="{fn}">{arg}</action>')
        lines.append('\t\t\t\t\t</actions>')
        lines.append('\t\t\t\t</action>')
        return "\n".join(lines)

    wlan.append(select_actions(
        [("tw_selected_wlan_kind", "1")],
        [("set", "tw_selected_wlan="), ("set", "tw_wlan_hidden_network=1"),
         ("set", "tw_wlan_password="), ("page", "wlan_add_name")]))
    wlan.append(select_actions(
        [("tw_selected_wlan_kind", "2")],
        [("wlaninfoselected", None), ("page", "wlan_network")]))
    wlan.append(select_actions(
        [("tw_selected_wlan_kind", "0"), ("tw_selected_wlan_encryption", "Open")],
        [("set", "tw_wlan_hidden_network=0"), ("set", "tw_wlan_password="),
         ("wlanconnect", None)]))
    wlan.append(select_actions(
        [("tw_selected_wlan_kind", "0"), ("tw_selected_wlan_encryption", "WEP")],
        [("set", "tw_wlan_notice=暂不支持 WEP 加密的网络")]))
    for enc in ("WPA", "WPA2", "WPA3"):
        wlan.append(select_actions(
            [("tw_selected_wlan_kind", "0"), ("tw_selected_wlan_encryption", enc)],
            [("set", "tw_wlan_hidden_network=0"), ("set", "tw_wlan_password="),
             ("page", "wlan_password")]))
    wlan.append('\n'.join([
        '\t\t\t\t<action role="details">',
        '\t\t\t\t\t<actions>',
        '\t\t\t\t\t\t<action function="wlaninfoselected"/>',
        '\t\t\t\t\t\t<action function="page">wlan_network</action>',
        '\t\t\t\t\t</actions>',
        '\t\t\t\t</action>',
    ]))
    wlan.append('''\t\t\t</wlanlist>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t</page>''')

    # Insert the <wlanlist> opening after card/list positions
    wlanlist_open = '\t\t\t<wlanlist style="skyward_wlan_list">\n' \
                    '\t\t\t\t<condition var1="tw_wlan_enabled" var2="1"/>\n' \
                    '\t\t\t\t<placement x="36" y="800" w="1008" h="960"/>\n' \
                    '\t\t\t\t<data name="tw_selected_wlan"/>'
    # Find index right before the first select action appended
    first_action_idx = next(i for i, s in enumerate(wlan) if '<action role="select">' in s)
    wlan.insert(first_action_idx, wlanlist_open)

    xml = put_page(xml, "wlan", "\n".join(wlan))

    password = '''\t\t<page name="wlan_password">
\t\t\t<template name="page"/>
\t\t\t<action>
\t\t\t\t<condition var1="tw_selected_wlan_encryption" var2="Open"/>
\t\t\t\t<actions>
\t\t\t\t\t<action function="set">tw_wlan_password=</action>
\t\t\t\t\t<action function="page">wlan</action>
\t\t\t\t\t<action function="wlanconnect"/>
\t\t\t\t</actions>
\t\t\t</action>
\t\t\t<text style="text_l">
\t\t\t\t<placement x="78" y="240"/>
\t\t\t\t<text>输入密码</text>
\t\t\t</text>
\t\t\t<text style="text_section">
\t\t\t\t<placement x="86" y="345"/>
\t\t\t\t<text>%tw_selected_wlan%</text>
\t\t\t</text>
''' + image("skyward_list_card", 36, 400, 1008, 280) + '''
\t\t\t<text style="text_wlan_label">
\t\t\t\t<placement x="86" y="430"/>
\t\t\t\t<text>密码</text>
\t\t\t</text>
\t\t\t<input>
\t\t\t\t<placement x="72" y="480" w="936" h="120"/>
\t\t\t\t<text>%tw_wlan_password%</text>
\t\t\t\t<data name="tw_wlan_password" mask="*"/>
\t\t\t\t<action function="page">wlan</action>
\t\t\t\t<action function="wlanconnect"/>
\t\t\t</input>
\t\t\t<fill color="%accent_color%">
\t\t\t\t<placement x="72" y="603" w="936" h="3"/>
\t\t\t</fill>
\t\t\t<text style="text_value">
\t\t\t\t<placement x="86" y="612"/>
\t\t\t\t<text>安全性：%tw_selected_wlan_encryption_text% · 8-63 位密码</text>
\t\t\t</text>
\t\t\t<template name="keyboardtemplate"/>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">wlan</action>
\t\t\t</action>
\t\t</page>'''
    xml = put_page(xml, "wlan_password", password)

    add_name = '''\t\t<page name="wlan_add_name">
\t\t\t<template name="page"/>
\t\t\t<text style="text_l">
\t\t\t\t<placement x="78" y="240"/>
\t\t\t\t<text>添加网络</text>
\t\t\t</text>
\t\t\t<text style="text_value">
\t\t\t\t<placement x="86" y="345"/>
\t\t\t\t<text>输入网络名称（SSID）</text>
\t\t\t</text>
''' + image("skyward_list_card", 36, 400, 1008, 280) + '''
\t\t\t<text style="text_wlan_label">
\t\t\t\t<placement x="86" y="430"/>
\t\t\t\t<text>网络名称</text>
\t\t\t</text>
\t\t\t<input>
\t\t\t\t<placement x="72" y="480" w="936" h="120"/>
\t\t\t\t<text>%tw_selected_wlan%</text>
\t\t\t\t<data name="tw_selected_wlan"/>
\t\t\t\t<action function="page">wlan_add_security</action>
\t\t\t</input>
\t\t\t<fill color="%accent_color%">
\t\t\t\t<placement x="72" y="603" w="936" h="3"/>
\t\t\t</fill>
\t\t\t<text style="text_value">
\t\t\t\t<placement x="86" y="612"/>
\t\t\t\t<text>可输入隐藏网络或手动指定网络名称</text>
\t\t\t</text>
\t\t\t<template name="keyboardtemplate"/>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">wlan</action>
\t\t\t</action>
\t\t</page>'''
    xml = put_page(xml, "wlan_add_name", add_name)

    security = ['\t\t<page name="wlan_add_security">',
                '\t\t\t<template name="page"/>',
                '\t\t\t<text style="text_l">\n\t\t\t\t<placement x="78" y="240"/>\n\t\t\t\t<text>安全性</text>\n\t\t\t</text>',
                '\t\t\t<text style="text_value">\n\t\t\t\t<placement x="86" y="345"/>\n\t\t\t\t<text>%tw_selected_wlan%</text>\n\t\t\t</text>',
                image("skyward_list_card", 36, 410, 1008, 375)]
    rows = [
        ("开放网络（无加密）", 472, "Open", "wlan", None),
        ("WPA/WPA2-Personal", 597, "WPA2", "wlan_password", None),
        ("WPA3-Personal", 722, "WPA3", "wlan_password", None),
    ]
    for label, cy, enc, target, _ in rows:
        y = cy - 60
        security.append(hit(36, y, 1008, 125,
                            '\t\t\t\t<action function="set">tw_selected_wlan_encryption=%s</action>\n'
                            '\t\t\t\t<action function="set">tw_wlan_password=</action>\n'
                            '\t\t\t\t<action function="set">tw_wlan_hidden_network=1</action>\n'
                            '\t\t\t\t<action function="page">%s</action>' % (enc, target)
                            + ('\n\t\t\t\t<action function="wlanconnect"/>' if target == "wlan" else "")))
        security.append(row_text(label, 96, cy))
        security.append(image("skyward_chevron", 964, cy - 24))
    security.append('''\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">wlan_add_name</action>
\t\t\t</action>
\t\t</page>''')
    xml = put_page(xml, "wlan_add_security", "\n".join(security))

    detail_labels = [
        ("状态", "%tw_wlan_detail_status%"),
        ("信号强度", "%tw_wlan_detail_signal%"),
        ("安全性", "%tw_wlan_detail_security%"),
        ("频段", "%tw_wlan_detail_band%"),
        ("IP 地址", "%tw_wlan_detail_ip%"),
        ("子网掩码", "%tw_wlan_detail_mask%"),
        ("路由器", "%tw_wlan_detail_gateway%"),
    ]
    detail = ['\t\t<page name="wlan_network">',
              '\t\t\t<template name="page"/>',
              '\t\t\t<text style="text_l">\n\t\t\t\t<placement x="78" y="240"/>\n\t\t\t\t<text>网络详情</text>\n\t\t\t</text>',
              '\t\t\t<text style="text_value">\n\t\t\t\t<placement x="86" y="345"/>\n\t\t\t\t<text>%tw_wlan_detail_title%</text>\n\t\t\t</text>',
              image("skyward_list_card", 36, 410, 1008, 820)]
    for index, (label, value) in enumerate(detail_labels):
        cy = 468 + index * 110
        detail.append(text(label, 86, cy - 28, "text_value"))
        detail.append(text(value, 400, cy - 28, "text_wlan_detail_value"))
    detail.append('''\t\t\t<button style="skyward_wlan_primary">
\t\t\t\t<conditions>
\t\t\t\t\t<condition var1="tw_wlan_detail_joined" var2="0"/>
\t\t\t\t\t<condition var1="tw_wlan_detail_out" var2="0"/>
\t\t\t\t</conditions>
\t\t\t\t<placement x="36" y="1620" w="492" h="120"/>
\t\t\t\t<text>连接</text>
\t\t\t\t<actions>
\t\t\t\t\t<action function="set">tw_wlan_password=</action>
\t\t\t\t\t<action function="set">tw_wlan_hidden_network=0</action>
\t\t\t\t\t<action function="page">wlan_password</action>
\t\t\t\t</actions>
\t\t\t</button>
\t\t\t<button style="skyward_wlan_secondary">
\t\t\t\t<condition var1="tw_wlan_detail_joined" var2="1"/>
\t\t\t\t<placement x="36" y="1620" w="492" h="120"/>
\t\t\t\t<text>断开连接</text>
\t\t\t\t<actions>
\t\t\t\t\t<action function="wlandisconnect"/>
\t\t\t\t\t<action function="page">wlan</action>
\t\t\t\t</actions>
\t\t\t</button>
\t\t\t<button style="skyward_wlan_danger">
\t\t\t\t<condition var1="tw_wlan_detail_saved" var2="1"/>
\t\t\t\t<placement x="552" y="1620" w="492" h="120"/>
\t\t\t\t<text>忘记网络</text>
\t\t\t\t<actions>
\t\t\t\t\t<action function="wlanforget"/>
\t\t\t\t\t<action function="page">wlan</action>
\t\t\t\t</actions>
\t\t\t</button>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">wlan</action>
\t\t\t</action>
\t\t</page>''')
    xml = put_page(xml, "wlan_network", "\n".join(detail))
    return xml


def make_download_pages(xml):
    romdl = ['\t\t<page name="romdl">',
             '\t\t\t<template name="page"/>',
             '\t\t\t<text style="text_l">\n\t\t\t\t<placement x="78" y="240"/>\n\t\t\t\t<text>ROM 下载</text>\n\t\t\t</text>',
             '\t\t\t<text style="text_value">\n\t\t\t\t<placement x="86" y="345"/>\n\t\t\t\t<text>通过 HTTPS 下载刷机包，完成后可直接安装</text>\n\t\t\t</text>',
             image("skyward_list_card", 36, 410, 1008, 150),
             hit(36, 410, 1008, 150, '\t\t\t\t<action function="page">nxdl_url</action>'),
             text("下载地址", 86, 430, "text_wlan_label"),
             text("%tw_rom_url%", 86, 482, "text_wlan_url",
                  conditions=wcond("tw_rom_url", "")),
             text("未设置（点击输入 HTTPS 链接）", 86, 482, "text_value",
                  conditions=wcond("tw_rom_url", "", "!=")),
             image("skyward_chevron", 964, 461),
             image("skyward_list_card", 36, 600, 1008, 125),
             hit(36, 600, 1008, 125, '''\t\t\t\t<action function="set">tw_back=romdl</action>
\t\t\t\t<action function="set">tw_action=romdl</action>
\t\t\t\t<action function="set">tw_action_param=%tw_rom_url%</action>
\t\t\t\t<action function="set">tw_has_action2=0</action>
\t\t\t\t<action function="set">tw_action_text1=ROM 下载</action>
\t\t\t\t<action function="set">tw_action_text2=%tw_rom_url%</action>
\t\t\t\t<action function="set">tw_complete_text1=下载完成</action>
\t\t\t\t<action function="set">tw_has_cancel=1</action>
\t\t\t\t<action function="set">tw_cancel_action=romdlstop</action>
\t\t\t\t<action function="set">tw_cancel_param=</action>
\t\t\t\t<action function="page">action_page</action>''',
                 conditions=wcond("tw_rom_url", "")),
             hit(36, 600, 1008, 125, '\t\t\t\t<action function="page">nxdl_url</action>',
                 conditions=wcond("tw_rom_url", "", "!=")),
             image("skyward_globe", 84, 620),
             row_text("开始下载并安装", 230, 662),
             image("skyward_chevron", 964, 638),
             image("skyward_list_card", 36, 760, 1008, 300),
             text("• 仅支持 HTTPS 直链，自动校验证书与主机名", 86, 790, "text_value"),
             text("• 文件保存到内部存储 Download 目录", 86, 850, "text_value"),
             text("• 下载完成后可直接进入安装流程", 86, 910, "text_value"),
             text("• 需要先连接可用的 Wi-Fi 网络", 86, 970, "text_value"),
             '''\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">extension_menu</action>
\t\t\t</action>
\t\t</page>''']
    xml = put_page(xml, "romdl", "\n".join(romdl))

    nxdl_url = '''\t\t<page name="nxdl_url">
\t\t\t<template name="page"/>
\t\t\t<text style="text_l">
\t\t\t\t<placement x="78" y="240"/>
\t\t\t\t<text>设置下载地址</text>
\t\t\t</text>
\t\t\t<text style="text_value">
\t\t\t\t<placement x="86" y="345"/>
\t\t\t\t<text>输入 ROM 刷机包的 HTTPS 直链</text>
\t\t\t</text>
''' + image("skyward_list_card", 36, 400, 1008, 280) + '''
\t\t\t<text style="text_wlan_label">
\t\t\t\t<placement x="86" y="430"/>
\t\t\t\t<text>下载地址（HTTPS）</text>
\t\t\t</text>
\t\t\t<input>
\t\t\t\t<placement x="72" y="480" w="936" h="120"/>
\t\t\t\t<text>%tw_rom_url%</text>
\t\t\t\t<data name="tw_rom_url"/>
\t\t\t\t<action function="page">romdl</action>
\t\t\t</input>
\t\t\t<fill color="%accent_color%">
\t\t\t\t<placement x="72" y="603" w="936" h="3"/>
\t\t\t</fill>
\t\t\t<text style="text_value">
\t\t\t\t<placement x="86" y="612"/>
\t\t\t\t<text>仅支持 HTTPS，例如 https://example.com/rom.zip</text>
\t\t\t</text>
\t\t\t<template name="keyboardtemplate"/>
\t\t\t<action>
\t\t\t\t<touch key="home"/>
\t\t\t\t<action function="page">main</action>
\t\t\t</action>
\t\t\t<action>
\t\t\t\t<touch key="back"/>
\t\t\t\t<action function="page">romdl</action>
\t\t\t</action>
\t\t</page>'''
    xml = put_page(xml, "nxdl_url", nxdl_url)
    return xml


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
    xml = make_mount_page(xml)
    xml = redesign_backup_page(xml)
    xml = polish_folder_input_page(xml)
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
    xml = make_skyward_wlan_pages(xml)
    xml = make_download_pages(xml)
    # Hide scrollbars in every list/logbox (still scrollable by touch).
    xml = re.sub(
        r'<fastscroll\b[^>]*/>',
        '<fastscroll linecolor="#00000000" rectcolor="#00000000" w="1" linew="0" rectw="0" recth="0"/>',
        xml,
    )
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


def write_zip(tmp, output, repo, theme):
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(tmp.rglob("*")):
            if path.is_file():
                rel = path.relative_to(tmp).as_posix()
                data = path.read_bytes()
                if twres_duplicate(rel, data, repo, theme):
                    continue
                info = zipfile.ZipInfo(rel, (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)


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


ICON_COLORS = {
    "install": "#1DCD3A", "backup": "#3482FF", "restore": "#7767F9",
    "mount": "#8C9DB0", "wipe": "#FA382E", "gear": "#8C9DB0",
    "power": "#FF6900", "globe": "#3482FF", "clock": "#FF6900",
    "terminal": "#8C9DB0", "usb": "#1DCD3A", "usb_drive": "#7767F9",
    "layers": "#7767F9", "phone": "#8C9DB0", "lock": "#3482FF",
    "more": "#8C9DB0", "folder": "#3482FF", "log": "#FF6900",
    "shield": "#7767F9", "wlan": "#3482FF", "battery": "#FA382E",
    "avb": "#FA382E", "users": "#3482FF", "partition": "#7767F9",
    "fix_context": "#1DCD3A", "inject": "#8C9DB0", "ramdisk": "#3482FF",
    "flash_current": "#1DCD3A", "kernel": "#7767F9", "bootloop": "#FF6900",
    "install_app": "#3482FF", "uninstall_app": "#FA382E", "unmap": "#8C9DB0",
    "merge": "#7767F9", "theme_stock": "#8C9DB0",
    "theme_keqing": "#7767F9", "theme_skyward": "#3482FF",
}


def draw_app_icon(name, color):
    scale = 4
    size = 84 * scale
    base = rgba(color)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    tile = Image.new("RGBA", (size, size), base)
    mask = squircle((size, size), "#FFFFFF", 28 * scale).getchannel("A")
    image.paste(tile, (0, 0), mask)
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
    elif name == "avb":
        line((42, 12, 66, 22, 62, 51, 42, 70, 22, 51, 18, 22, 42, 12), 4)
        line((22, 62, 62, 22), 5)
    elif name == "users":
        ellipse((16, 15, 36, 35), width=4)
        ellipse((47, 20, 63, 36), width=4)
        arc((10, 38, 44, 73), 180, 360, 4)
        arc((43, 41, 73, 70), 180, 360, 4)
    elif name == "partition":
        for x in (16, 46):
            for y in (16, 46):
                rectangle((x, y, x + 22, y + 22), width=4, radius=4)
    elif name == "fix_context":
        rectangle((18, 12, 62, 72), width=4, radius=6)
        line((28, 30, 53, 30), 3)
        line((28, 42, 37, 51, 56, 30), 4)
    elif name == "inject":
        line((22, 18, 50, 46), 5)
        line((16, 24, 28, 12), 4)
        line((42, 38, 56, 52), 4)
        line((50, 46, 65, 61), 4)
        line((61, 55, 69, 55), 4)
    elif name == "ramdisk":
        ellipse((15, 12, 65, 32), width=4)
        line((15, 22, 15, 48), 4)
        line((65, 22, 65, 48), 4)
        arc((15, 32, 65, 56), 0, 180, 4)
        line((42, 43, 42, 69), 4)
        line((31, 58, 42, 69, 53, 58), 4)
    elif name == "flash_current":
        rectangle((21, 10, 59, 74), width=4, radius=7)
        line((40, 25, 40, 51), 4)
        line((30, 42, 40, 52, 50, 42), 4)
        line((29, 62, 51, 62), 4)
    elif name == "kernel":
        rectangle((23, 23, 61, 61), width=4, radius=5)
        rectangle((32, 32, 52, 52), width=3, radius=2)
        for pos in (28, 42, 56):
            line((pos, 12, pos, 23), 3)
            line((pos, 61, pos, 72), 3)
            line((12, pos, 23, pos), 3)
            line((61, pos, 72, pos), 3)
    elif name == "bootloop":
        arc((15, 15, 69, 69), 35, 205, 5)
        arc((15, 15, 69, 69), 215, 385, 5)
        polygon(((16, 18), (30, 16), (27, 31)))
        polygon(((68, 66), (54, 68), (57, 53)))
    elif name == "install_app":
        rectangle((17, 17, 67, 67), width=4, radius=10)
        line((42, 28, 42, 56), 5)
        line((28, 42, 56, 42), 5)
    elif name == "uninstall_app":
        rectangle((17, 17, 67, 67), width=4, radius=10)
        line((28, 42, 56, 42), 5)
    elif name == "unmap":
        rectangle((12, 17, 38, 42), width=4, radius=5)
        rectangle((46, 42, 72, 67), width=4, radius=5)
        line((35, 38, 48, 46), 4)
        line((25, 63, 62, 20), 5)
    elif name == "merge":
        line((18, 16, 18, 32, 42, 48, 42, 68), 4)
        line((66, 16, 66, 32, 42, 48), 4)
        line((31, 55, 42, 68, 53, 55), 4)
        line((13, 16, 23, 16), 4)
        line((61, 16, 71, 16), 4)
    elif name == "theme_stock":
        for y, knob in ((22, 30), (42, 54), (62, 38)):
            line((16, y, 68, y), 4)
            ellipse((knob - 7, y - 7, knob + 7, y + 7), fill="#FFFFFF")
    elif name == "theme_keqing":
        polygon(((42, 10), (50, 31), (72, 32), (55, 47), (61, 70), (42, 56), (23, 70), (29, 47), (12, 32), (34, 31)))
        ellipse((38, 35, 46, 43), fill=color)
    elif name == "theme_skyward":
        line((42, 66, 42, 18), 6)
        line((25, 35, 42, 18, 59, 35), 6)
        line((18, 57, 29, 66), 4)
        line((66, 57, 55, 66), 4)
        arc((15, 35, 69, 79), 20, 160, 4)
    return image.resize((84, 84), Image.Resampling.LANCZOS)


def generate_theme_previews(tmp):
    for name, dark in (("light", False), ("dark", True)):
        preview = Image.new("RGBA", (492, 220), (0, 0, 0, 0))
        draw = ImageDraw.Draw(preview)
        for y in range(220):
            color = (83 + y // 18, 126 + y // 8, 229 + y // 14, 255) if dark else (95 + y // 16, 143 + y // 7, 252 - y // 18, 255)
            draw.line((0, y, 491, y), fill=color)
        mask = squircle((492, 220), "#FFFFFF", 34).getchannel("A")
        base = Image.new("RGBA", (492, 220), (0, 0, 0, 0))
        base.paste(preview, (0, 0), mask)
        draw = ImageDraw.Draw(base)
        for y in (48, 128):
            draw.rounded_rectangle((28, y, 464, y + 66), radius=15, fill="#26365A66" if dark else "#FFFFFF55")
            draw.rounded_rectangle((56, y + 20, 350, y + 27), radius=4, fill="#9CBEF0" if dark else "#4978C6")
            draw.rounded_rectangle((56, y + 40, 270, y + 47), radius=4, fill="#9CBEF0" if dark else "#4978C6")
        base.save(tmp / "images" / f"skyward_theme_{name}.png")
    selected = Image.new("RGBA", (492, 220), (0, 0, 0, 0))
    ImageDraw.Draw(selected).rounded_rectangle((5, 5, 486, 214), radius=34, outline=rgba(ACCENT), width=8)
    selected.save(tmp / "images" / "skyward_theme_selected.png")


def generate_about_background(tmp):
    from PIL import ImageFilter

    width, height = 1080, 1920
    top = (25, 20, 45) if DARK else (232, 222, 250)
    bottom = (0, 0, 0) if DARK else (243, 243, 243)
    background = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(background)
    for y in range(height):
        amount = min(1.0, y / (height * 0.82))
        color = tuple(round(top[i] * (1 - amount) + bottom[i] * amount) for i in range(3)) + (255,)
        draw.line((0, y, width, y), fill=color)
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    if DARK:
        glow_draw.ellipse((-360, 100, 760, 1250), fill=(134, 73, 160, 80))
        glow_draw.ellipse((480, -220, 1420, 900), fill=(77, 85, 160, 65))
    else:
        glow_draw.ellipse((-360, 180, 780, 1320), fill=(255, 174, 207, 115))
        glow_draw.ellipse((500, -240, 1420, 920), fill=(157, 184, 255, 85))
        glow_draw.ellipse((80, 480, 1120, 1420), fill=(255, 214, 226, 65))
    background = Image.alpha_composite(background, glow.filter(ImageFilter.GaussianBlur(220)))
    background.save(tmp / "images" / "skyward_about_bg.png")


def generate_battery_assets(tmp):
    for level in (0, 10, 20, 30, 50, 70, 90, 100):
        color = "#1DCD3A" if level == 100 else DANGER if level <= 20 else "#FF6900" if level == 30 else TEXT
        battery = Image.new("RGBA", (62, 36), (0, 0, 0, 0))
        draw = ImageDraw.Draw(battery)
        draw.rounded_rectangle((1, 3, 55, 33), radius=8, outline=rgba(color), width=3)
        draw.rounded_rectangle((57, 12, 61, 24), radius=2, fill=rgba(color))
        if level:
            right = 6 + round(45 * level / 100)
            draw.rounded_rectangle((5, 7, right, 29), radius=5, fill=rgba(color))
        battery.save(tmp / "images" / f"skyward_battery_{level}.png")
    charging = Image.new("RGBA", (62, 36), (0, 0, 0, 0))
    draw = ImageDraw.Draw(charging)
    draw.rounded_rectangle((1, 3, 55, 33), radius=8, fill="#1DCD3A")
    draw.rounded_rectangle((57, 12, 61, 24), radius=2, fill="#1DCD3A")
    charging.save(tmp / "images/skyward_battery_charging.png")
    bolt = Image.new("RGBA", (20, 28), (0, 0, 0, 0))
    ImageDraw.Draw(bolt).polygon(((13, 0), (3, 15), (9, 15), (6, 27), (17, 10), (11, 10)), fill=rgba(TEXT))
    bolt.save(tmp / "images/skyward_status_bolt.png")


def generate_mount_switches(tmp):
    for name, selected in (("true", True), ("false", False)):
        track = rounded((112, 64), ACCENT if selected else TRACK, 32)
        draw = ImageDraw.Draw(track)
        x = 54 if selected else 6
        draw.ellipse((x, 6, x + 52, 58), fill="#FFFFFF")
        track.save(tmp / "images" / f"skyward_mount_switch_{name}.png")


def generate_signature(tmp, repo):
    image = Image.new("RGBA", (420, 70), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    main_font = ImageFont.truetype(str(repo / "themes/skyward/fonts/MiSansVF.ttf"), 42)
    heart_font = ImageFont.truetype(str(repo / "themes/skyward/fonts/NotoSansGeorgian-Regular.ttf"), 42)
    main = "© 2026 情若相惜"
    heart = " ღ"
    width = draw.textlength(main, font=main_font) + draw.textlength(heart, font=heart_font)
    x = (420 - width) / 2
    color = rgba("#C5A9D0" if DARK else "#A987AE")
    draw.text((x, 5), main, font=main_font, fill=color)
    draw.text((x + draw.textlength(main, font=main_font), 5), heart, font=heart_font, fill=color)
    image.save(tmp / "images/skyward_signature.png")


def generate_spec_icons(tmp):
    scale = 4
    for name in ("phone", "chip", "ram", "resolution", "storage", "codename", "slot", "data"):
        symbol = Image.new("RGBA", (64 * scale, 64 * scale), (0, 0, 0, 0))
        draw = ImageDraw.Draw(symbol)
        ink = rgba("#D6BDE6" if DARK else "#8B6FA2")

        def box(values):
            return tuple(round(value * scale) for value in values)

        def line(points, width=3):
            draw.line([box(point) for point in points], fill=ink, width=width * scale, joint="curve")

        def rectangle(values, radius=0, width=3):
            if radius:
                draw.rounded_rectangle(box(values), radius=radius * scale, outline=ink, width=width * scale)
            else:
                draw.rectangle(box(values), outline=ink, width=width * scale)

        def ellipse(values, width=3):
            draw.ellipse(box(values), outline=ink, width=width * scale)

        if name == "phone":
            rectangle((18, 7, 46, 57), 6, 4)
            line(((26, 48), (38, 48)), 3)
        elif name == "chip":
            rectangle((14, 14, 50, 50), 3, 4)
            rectangle((24, 24, 40, 40), 2, 3)
            for offset in (21, 32, 43):
                line(((offset, 7), (offset, 13)), 3)
                line(((offset, 51), (offset, 57)), 3)
                line(((7, offset), (13, offset)), 3)
                line(((51, offset), (57, offset)), 3)
        elif name == "ram":
            rectangle((6, 17, 58, 46), 5, 4)
            for x in (17, 32, 47):
                rectangle((x - 5, 25, x + 5, 38), 1, 2)
                line(((x, 47), (x, 56)), 3)
        elif name == "resolution":
            line(((9, 24), (9, 9), (24, 9)), 4)
            line(((40, 9), (55, 9), (55, 24)), 4)
            line(((9, 40), (9, 55), (24, 55)), 4)
            line(((40, 55), (55, 55), (55, 40)), 4)
            line(((22, 42), (42, 22)), 3)
        elif name == "storage":
            line(((18, 7), (38, 7), (48, 17), (48, 56), (16, 56), (16, 7), (18, 7)), 4)
            line(((23, 8), (23, 22), (41, 22), (41, 12)), 3)
            rectangle((25, 36, 39, 49), 2, 3)
        elif name == "codename":
            line(((7, 17), (34, 17), (56, 32), (34, 47), (7, 47), (7, 17)), 4)
            ellipse((14, 27, 23, 36), 3)
        elif name == "slot":
            line(((11, 23), (51, 23), (42, 14)), 4)
            line(((51, 23), (42, 32)), 4)
            line(((53, 43), (13, 43), (22, 34)), 4)
            line(((13, 43), (22, 52)), 4)
        else:
            ellipse((9, 7, 55, 23), 4)
            line(((9, 15), (9, 49)), 4)
            line(((55, 15), (55, 49)), 4)
            draw.arc(box((9, 23, 55, 39)), 0, 180, fill=ink, width=3 * scale)
            draw.arc(box((9, 39, 55, 57)), 0, 180, fill=ink, width=4 * scale)
        symbol = symbol.resize((64, 64), Image.Resampling.LANCZOS)
        icon = squircle((64, 64), "#302838" if DARK else "#EEEAF6", 18)
        icon.alpha_composite(symbol)
        icon.save(tmp / "images" / f"skyward_spec_{name}.png")


def mix_color(a, b, t):
    ra, rb = rgba(a), rgba(b)
    return "#%02X%02X%02X" % tuple(round(ra[i] * (1 - t) + rb[i] * t) for i in range(3))


def wlan_fan_image(level, lit, unlit, size=78, scale=4):
    canvas = size * scale
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    cx = cy = canvas / 2.0
    radius = 27.0 * scale
    width = 0.17 * radius
    dot = 0.13 * radius
    apex = cy + (radius - dot) / 2.0
    lit_color, unlit_color = rgba(lit), rgba(unlit)
    for index, reach in enumerate((0.42, 0.71, 1.0)):
        color = lit_color if index < level else unlit_color
        arc = radius * reach
        draw.arc((cx - arc, apex - arc, cx + arc, apex + arc), 225, 315,
                 fill=color, width=max(1, round(width)))
    draw.ellipse((cx - dot, apex - dot, cx + dot, apex + dot), fill=lit_color)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def wlan_lock_image(color, size=(30, 36), scale=8):
    width, height = size[0] * scale, size[1] * scale
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    ink = rgba(color)
    h = (size[1] - 4) * scale
    body_w, body_h = 0.84 * h, 0.6 * h
    stroke = max(1, round(0.13 * h))
    shackle = 0.25 * h
    top = (height - h) / 2.0
    body = top + h - body_h
    cx = width / 2.0
    cy = top + shackle + stroke / 2.0
    draw.arc((cx - shackle, cy - shackle, cx + shackle, cy + shackle), 180, 360,
             fill=ink, width=stroke)
    draw.line((cx - shackle, cy, cx - shackle, body), fill=ink, width=stroke)
    draw.line((cx + shackle, cy, cx + shackle, body), fill=ink, width=stroke)
    draw.rounded_rectangle((cx - body_w / 2, body, cx + body_w / 2, body + body_h),
                           radius=max(1, round(0.12 * h)), fill=ink)
    return image.resize(size, Image.Resampling.LANCZOS)


def wlan_round_image(background, mark, size=64, scale=4):
    canvas = size * scale
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((0, 0, canvas - 1, canvas - 1), fill=rgba(background))
    cx = cy = canvas / 2.0
    k = scale * size / 64.0
    w, h, stroke = 10 * k, 18 * k, max(1, round(4 * k))
    x0, x1 = cx - w / 2 + stroke / 2, cx + w / 2 - stroke / 2
    y0, y1 = cy - h / 2 + stroke / 2, cy + h / 2 - stroke / 2
    draw.line((x0, y0, x1, cy), fill=rgba(mark), width=stroke)
    draw.line((x1, cy, x0, y1), fill=rgba(mark), width=stroke)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def wlan_tag_image(text, color, fill, font_path, scale=4):
    font = ImageFont.truetype(str(font_path), 26 * scale)
    probe = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    bbox = ImageDraw.Draw(probe).textbbox((0, 0), text, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad, stroke, height = 12 * scale, 2 * scale, 36 * scale
    width = int(text_w + pad * 2 + stroke * 2)
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=10 * scale, fill=rgba(fill))
    draw.rounded_rectangle((stroke, stroke, width - 1 - stroke, height - 1 - stroke),
                           radius=max(1, 10 * scale - stroke), outline=rgba(color), width=stroke)
    draw.text(((width - text_w) / 2 - bbox[0], (height - text_h) / 2 - bbox[1]),
              text, font=font, fill=rgba(color))
    return image.resize((max(1, round(width / scale)), max(1, round(height / scale))),
                        Image.Resampling.LANCZOS)


def generate_assets(repo, theme, tmp, card_sizes):
    generate_theme_previews(tmp)
    generate_about_background(tmp)
    generate_mount_switches(tmp)
    generate_signature(tmp, repo)
    generate_spec_icons(tmp)
    generate_battery_assets(tmp)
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
    squircle((1008, 116), CARD, 48).save(tmp / "images/skyward_tab_card.png")
    rounded((1008, 96), SEARCH, 48).save(tmp / "images/skyward_search_card.png")
    search_icon = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    search_draw = ImageDraw.Draw(search_icon)
    search_draw.ellipse((4, 4, 32, 32), outline=rgba(SUBTITLE), width=3)
    search_draw.line((30, 30, 43, 43), fill=rgba(SUBTITLE), width=3)
    search_icon.save(tmp / "images/skyward_search_icon.png")
    rounded((1008, 96), SEARCH, 48).save(tmp / "images/skyward_search_field.png")
    cancel = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    cancel_draw = ImageDraw.Draw(cancel)
    cancel_draw.line((14, 14, 58, 58), fill=rgba(TEXT), width=5)
    cancel_draw.line((58, 14, 14, 58), fill=rgba(TEXT), width=5)
    cancel.save(tmp / "images/skyward_search_cancel.png")
    clear = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    clear_draw = ImageDraw.Draw(clear)
    clear_draw.ellipse((0, 0, 47, 47), fill=rgba(TRACK))
    clear_draw.line((16, 16, 32, 32), fill=rgba(SUBTITLE), width=3)
    clear_draw.line((16, 32, 32, 16), fill=rgba(SUBTITLE), width=3)
    clear.save(tmp / "images/skyward_search_clear.png")
    avatar = Image.open(repo / "themes/skyward/icons/device_avatar.png").convert("RGBA")
    if DARK:
        pixels = avatar.load()
        for y in range(avatar.height):
            for x in range(avatar.width):
                red, green, blue, alpha = pixels[x, y]
                if alpha:
                    amount = min(1.0, max(0.0, (red - 221) / 34))
                    ink = round(51 + 89 * amount)
                    pixels[x, y] = (ink, ink, ink, alpha)
    avatar.save(tmp / "images/skyward_device_avatar.png")
    for width, height in card_sizes:
        squircle((width, height), CARD, min(48, height // 2)).save(
            tmp / "images" / f"skyward_card_{width}x{height}.png"
        )
    rounded((1008, 64), TRACK, 30).save(tmp / "images/progress_empty.png")
    rounded((1008, 64), ACCENT, 30).save(tmp / "images/progress_fill.png")
    rounded((936, 42), TRACK, 21).save(tmp / "images/skyward_value_track.png")
    rounded((936, 42), ACCENT, 21).save(tmp / "images/skyward_value_fill.png")
    rounded((62, 36), "#1DCD3A", 10).save(tmp / "images/skyward_status_battery.png")
    status_lock = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    lock_draw = ImageDraw.Draw(status_lock)
    lock_draw.rounded_rectangle((5, 13, 27, 29), radius=4, fill=rgba(TEXT))
    lock_draw.arc((9, 2, 23, 18), 180, 360, fill=rgba(TEXT), width=4)
    status_lock.save(tmp / "images/skyward_status_lock.png")
    status_unlock = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    unlock_draw = ImageDraw.Draw(status_unlock)
    unlock_draw.rounded_rectangle((5, 13, 27, 29), radius=4, fill=rgba(TEXT))
    unlock_draw.arc((12, 2, 27, 19), 175, 310, fill=rgba(TEXT), width=4)
    unlock_draw.line((12, 10, 12, 16), fill=rgba(TEXT), width=4)
    status_unlock.save(tmp / "images/skyward_status_unlock.png")
    tint(tmp / "images/fab_selectfolder.png", ACCENT)
    for name, color in (
        ("slider", BUTTON), ("slider_used", ACCENT),
        ("slider_danger", DANGER_CONTAINER), ("slider_danger_used", DANGER),
        ("skyward_confirm", "#1D2840" if DARK else "#EBF2FE"),
        ("skyward_confirm_used", f"{ACCENT}99"),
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
        ("skyward_confirm_touch", ACCENT, "#FFFFFF"),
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
    ImageDraw.Draw(back).line((44, 14, 24, 36, 44, 58), fill=rgba(TEXT), width=5, joint="curve")
    back.save(tmp / "images/skyward_back.png")
    chevron = Image.new("RGBA", (30, 48), (0, 0, 0, 0))
    ImageDraw.Draw(chevron).line((6, 6, 22, 24, 6, 42), fill=rgba(CHEVRON), width=3, joint="curve")
    chevron.save(tmp / "images/skyward_chevron.png")
    handle = Image.new("RGBA", (56, 56), (0, 0, 0, 0))
    ImageDraw.Draw(handle).ellipse((1, 1, 54, 54), fill="#FFFFFF", outline=ACCENT, width=10)
    handle.save(tmp / "images/handle.png")

    for name in ICON_NAMES:
        shutil.copyfile(
            repo / f"themes/skyward/icons/{name}.png",
            tmp / "images" / f"skyward_{name}.png",
        )
    for alias, name in ALIASES.items():
        shutil.copyfile(tmp / "images" / f"skyward_{name}.png", tmp / "images" / f"skyward_{alias}.png")

    # Skyward WLAN UI assets
    faint_on_accent = mix_color(ACCENT, "#FFFFFF", 0.35)
    for level in range(4):
        wlan_fan_image(level, TEXT, CHEVRON).save(
            tmp / "images" / f"skyward_wlan_fan_{level}.png"
        )
        wlan_fan_image(level, "#FFFFFF", faint_on_accent).save(
            tmp / "images" / f"skyward_wlan_fan_lit_{level}.png"
        )
    wlan_lock_image(VALUE).save(tmp / "images/skyward_wlan_lock.png")
    wlan_lock_image("#FFFFFF").save(tmp / "images/skyward_wlan_lock_lit.png")
    wlan_round_image(ROUND, ROUND_MARK).save(tmp / "images/skyward_wlan_round.png")
    wlan_round_image("#FFFFFF38", "#FFFFFF").save(tmp / "images/skyward_wlan_round_lit.png")
    tag_font = repo / "themes/skyward/fonts/MiSansVF.ttf"
    for key, label in (("5g", "5G"), ("6g", "6G"), ("24_5", "2.4G/5G"),
                       ("5_6", "5G/6G"), ("24_6", "2.4G/6G"), ("24_5_6", "2.4G/5G/6G")):
        wlan_tag_image(label, VALUE, CARD, tag_font).save(
            tmp / f"images/skyward_wlan_tag_{key}.png"
        )
    squircle((1008, 145), ACCENT, 48).save(tmp / "images/skyward_wlan_joined_card.png")
    squircle((492, 120), ACCENT, 40).save(tmp / "images/skyward_wlan_primary_half.png")
    squircle((492, 120), CARD, 40).save(tmp / "images/skyward_wlan_secondary_half.png")
    squircle((492, 120), CARD, 40).save(tmp / "images/skyward_wlan_danger_half.png")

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
    dark = output.parent.name == "skyward_dark"
    configure_palette(dark)
    theme = root / "bootable/recovery/gui/theme"
    repo = root / "device/nubia/NX819J"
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
    if not dark:
        make_splash_assets(repo, theme)
    shutil.copyfile(repo / "themes/skyward/splashlogo.png", tmp / "images/skyward_splash.png")
    shutil.copyfile(repo / "themes/skyward/splashteamwin.png", tmp / "images/skyward_teamwin.png")
    write_zip(tmp, output, repo, theme)
    print(f"已生成 {output} ({output.stat().st_size} 字节)")


if __name__ == "__main__":
    main()
