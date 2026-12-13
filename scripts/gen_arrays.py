import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

TEMPLATE_DIR = "pif_template"
PIF_JSON = "Pif-props.json"
KEYBOX_XML = "Keybox.xml"


def get_first(data: dict, keys: list[str], default: str = "") -> str:
    for k in keys:
        if k in data and data[k] not in (None, ""):
            return str(data[k]).strip()
    return default


def clean_pem(text: str) -> str:
    return " ".join(line.strip() for line in text.strip().splitlines() if line.strip())


def build_arrays_xml() -> None:
    with open(PIF_JSON, "r", encoding="utf-8") as f:
        props = json.load(f)

    device_props = [
        ("MANUFACTURER", get_first(props, ["MANUFACTURER"])),
        ("MODEL", get_first(props, ["MODEL"])),
        ("FINGERPRINT", get_first(props, ["FINGERPRINT"])),
        ("BRAND", get_first(props, ["BRAND"])),
        ("PRODUCT", get_first(props, ["PRODUCT"])),
        ("DEVICE", get_first(props, ["DEVICE"])),
        (
            "VERSION.SECURITY_PATCH",
            get_first(props, ["VERSION.SECURITY_PATCH", "SECURITY_PATCH"]),
        ),
        (
            "VERSION.DEVICE_INITIAL_SDK_INT",
            get_first(
                props,
                [
                    "VERSION.DEVICE_INITIAL_SDK_INT",
                    "DEVICE_INITIAL_SDK_INT",
                    "FIRST_API_LEVEL",
                ],
            ),
        ),
    ]

    tree = ET.parse(KEYBOX_XML)
    root = tree.getroot()
    keybox_items: list[str] = []

    # Nhận cả "ecdsa" lẫn "ec", giữ đúng thứ tự EC trước, RSA sau
    alg_groups = [
        ("EC", ("ecdsa", "ec")),
        ("RSA", ("rsa",)),
    ]
    for label, valid_algs in alg_groups:
        group_count = 0
        for key_el in root.findall(".//Key"):
            alg = key_el.attrib.get("algorithm", "").strip().lower()
            if alg in valid_algs:
                priv = key_el.find("PrivateKey")
                if priv is not None and priv.text:
                    keybox_items.append(clean_pem(priv.text))
                    group_count += 1
                for cert in key_el.findall(".//Certificate"):
                    if cert.text:
                        keybox_items.append(clean_pem(cert.text))
                        group_count += 1
        print(f"Keybox {label}: đọc được {group_count} mục.")

    if not any(v for _, v in device_props):
        sys.exit("Lỗi: Không đọc được dữ liệu hợp lệ từ Pif-props.json")
    if len(keybox_items) < 2:
        sys.exit("Lỗi: Không tìm thấy đủ khóa EC/RSA trong Keybox.xml")

    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<resources>",
        '    <string-array name="device_props">',
    ]
    for k, v in device_props:
        if v:
            lines.append(f"        <item>{escape(f'{k}:{v}')}</item>")
    lines.append("    </string-array>")
    lines.append('    <string-array name="keybox">')
    for item in keybox_items:
        lines.append(f"        <item>{escape(item)}</item>")
    lines.append("    </string-array>")
    lines.append("</resources>")

    arrays_path = os.path.join(TEMPLATE_DIR, "res", "values", "arrays.xml")
    os.makedirs(os.path.dirname(arrays_path), exist_ok=True)
    with open(arrays_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(
        f"Đã cập nhật {arrays_path}: {sum(1 for _, v in device_props if v)} props, {len(keybox_items)} mục keybox."
    )


def bump_version(version_code: str, version_name: str) -> None:
    yml_path = os.path.join(TEMPLATE_DIR, "apktool.yml")
    with open(yml_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Apktool 3.x đọc versionCode trực tiếp bằng Integer.parseInt, không bọc dấu nháy
    if "versionCode:" in content:
        content = re.sub(
            r"versionCode:\s*['\"]?[^'\n\"]*['\"]?",
            f"versionCode: {version_code}",
            content,
        )
    else:
        content += f"\nversionInfo:\n  versionCode: {version_code}\n"

    if "versionName:" in content:
        content = re.sub(
            r"versionName:\s*['\"]?[^'\n\"]*['\"]?",
            f"versionName: {version_name}",
            content,
        )
    else:
        content += f"  versionName: {version_name}\n"

    with open(yml_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"Đã nâng phiên bản APK -> versionCode={version_code}, versionName={version_name}")


if __name__ == "__main__":
    v_code = os.environ["APK_VERSION_CODE"]
    v_name = os.environ["APK_VERSION_NAME"]
    build_arrays_xml()
    bump_version(v_code, v_name)
    
