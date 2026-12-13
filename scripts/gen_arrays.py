import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

TEMPLATE_DIR = "pif_template"
PIF_JSON = "Pif-props.json"
KEYBOX_XML = "Keybox.xml"
ANDROID_NS = "http://schemas.android.com/apk/res/android"
A = f"{{{ANDROID_NS}}}"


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

    for label, valid_algs in [("EC", ("ecdsa", "ec")), ("RSA", ("rsa",))]:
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


def patch_manifest() -> None:
    manifest_path = os.path.join(TEMPLATE_DIR, "AndroidManifest.xml")
    ET.register_namespace("android", ANDROID_NS)
    tree = ET.parse(manifest_path)
    root = tree.getroot()

    # 1. Thêm các quyền cần thiết cho tự kiểm tra và cài đặt
    needed_perms = [
        "android.permission.INTERNET",
        "android.permission.REQUEST_INSTALL_PACKAGES",
        "android.permission.RECEIVE_BOOT_COMPLETED",
        "android.permission.POST_NOTIFICATIONS",
    ]
    existing_perms = {
        el.attrib.get(f"{A}name") for el in root.findall("uses-permission")
    }
    for perm in needed_perms:
        if perm not in existing_perms:
            el = ET.Element("uses-permission", {f"{A}name": perm})
            root.insert(0, el)

    # 2. Bật hasCode="true" để Android nạp classes.dex
    app = root.find("application")
    if app is None:
        app = ET.SubElement(root, "application")
    app.set(f"{A}hasCode", "true")
    app.set(f"{A}label", "PIF Updater")

    existing_components = {
        el.attrib.get(f"{A}name") for el in list(app)
    }

    # 3. Đăng ký MainActivity
    if "com.pif.updater.MainActivity" not in existing_components:
        act = ET.SubElement(
            app,
            "activity",
            {
                f"{A}name": "com.pif.updater.MainActivity",
                f"{A}exported": "true",
                f"{A}label": "PIF Updater",
            },
        )
        flt = ET.SubElement(act, "intent-filter")
        ET.SubElement(flt, "action", {f"{A}name": "android.intent.action.MAIN"})
        ET.SubElement(flt, "category", {f"{A}name": "android.intent.category.LAUNCHER"})

    # 4. Đăng ký UpdateJobService
    if "com.pif.updater.UpdateJobService" not in existing_components:
        ET.SubElement(
            app,
            "service",
            {
                f"{A}name": "com.pif.updater.UpdateJobService",
                f"{A}permission": "android.permission.BIND_JOB_SERVICE",
                f"{A}exported": "false",
            },
        )

    # 5. Đăng ký InstallReceiver
    if "com.pif.updater.InstallReceiver" not in existing_components:
        ET.SubElement(
            app,
            "receiver",
            {
                f"{A}name": "com.pif.updater.InstallReceiver",
                f"{A}exported": "false",
            },
        )

    tree.write(manifest_path, encoding="utf-8", xml_declaration=True)
    print("Đã vá AndroidManifest.xml (bật hasCode và thêm thành phần Updater).")


def bump_version(version_code: str, version_name: str) -> None:
    yml_path = os.path.join(TEMPLATE_DIR, "apktool.yml")
    with open(yml_path, "r", encoding="utf-8") as f:
        content = f.read()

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

    # Đảm bảo minSdkVersion >= 26 và targetSdkVersion >= 34 cho NotificationChannel & PackageInstaller
    if "minSdkVersion:" in content:
        def clamp_min(m):
            val = int(re.sub(r"\D", "", m.group(1)) or "26")
            return f"minSdkVersion: {max(val, 26)}"
        content = re.sub(r"minSdkVersion:\s*['\"]?(\d+)['\"]?", clamp_min, content)
    else:
        content += "\nsdkInfo:\n  minSdkVersion: 26\n  targetSdkVersion: 34\n"

    if "targetSdkVersion:" in content:
        def clamp_target(m):
            val = int(re.sub(r"\D", "", m.group(1)) or "34")
            return f"targetSdkVersion: {max(val, 34)}"
        content = re.sub(r"targetSdkVersion:\s*['\"]?(\d+)['\"]?", clamp_target, content)

    with open(yml_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"Đã nâng phiên bản APK -> versionCode={version_code}, versionName={version_name}")


if __name__ == "__main__":
    v_code = os.environ["APK_VERSION_CODE"]
    v_name = os.environ["APK_VERSION_NAME"]
    build_arrays_xml()
    patch_manifest()
    bump_version(v_code, v_name)
    
