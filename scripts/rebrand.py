#!/usr/bin/env python3
"""Turn a checkout of DrKLO/Telegram into MAX Chat. Usage: rebrand.py <source-dir>"""
import colorsys, json, os, re, shutil, sys
from pathlib import Path

NAME, PACKAGE = "MAX Chat", "com.maxchat.app"
BRAND = Path(__file__).resolve().parent.parent / "branding" / "res"
src = Path(sys.argv[1]).resolve()
main = src / "TMessagesProj/src/main"
res = main / "res"

api_id = os.environ.get("API_ID", "").strip()
api_hash = os.environ.get("API_HASH", "").strip()
if not re.fullmatch(r"\d+", api_id) or not re.fullmatch(r"[0-9a-f]{32}", api_hash):
    sys.exit("API_ID / API_HASH secrets are missing or malformed")

def edit(path, pattern, repl, required=True):
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(pattern, repl, text)
    if required and not n:
        sys.exit(f"pattern not found in {path}: {pattern}")
    path.write_text(new, encoding="utf-8")

# API keys and fork settings
vars_ = main / "java/org/telegram/messenger/BuildVars.java"
edit(vars_, r"APP_ID = \d+;", f"APP_ID = {api_id};")
edit(vars_, r'APP_HASH = "[^"]*";', f'APP_HASH = "{api_hash}";')
for flag, value in (("CHECK_UPDATES", "false"), ("SUPPORTS_PASSKEYS", "false"),
                    ("SUPPORTS_FPNV", "false"), ("IS_BILLING_UNAVAILABLE", "true")):
    edit(vars_, rf"(boolean {flag} = )(true|false);", rf"\g<1>{value};")

# Package id
edit(src / "gradle.properties", r"APP_PACKAGE=.*", f"APP_PACKAGE={PACKAGE}")
gs = src / "TMessagesProj_App/google-services.json"
data = json.loads(gs.read_text())
for client in data["client"]:
    info = client["client_info"]["android_client_info"]
    info["package_name"] = info["package_name"].replace("org.telegram.messenger", PACKAGE)
gs.write_text(json.dumps(data, indent=2))

# Own contacts account type, so it does not clash with an installed Telegram
contacts = main / "java/org/telegram/messenger/ContactsController.java"
edit(contacts, r'(getAccountsByType\(|new Account\([^;\n]*, )"org\.telegram\.messenger"', rf'\g<1>"{PACKAGE}"')
for f in ("auth.xml", "sync_contacts.xml"):
    edit(res / "xml" / f, r'accountType="org\.telegram\.messenger"', f'accountType="{PACKAGE}"')
edit(res / "xml/auth_menu.xml", r'targetPackage="org\.telegram\.messenger"', f'targetPackage="{PACKAGE}"')

# Only the two ARM ABIs: smaller APK and a much shorter build
edit(src / "TMessagesProj_App/build.gradle",
     r'abiFilters "armeabi-v7a", "arm64-v8a", "x86", "x86_64"', 'abiFilters "armeabi-v7a", "arm64-v8a"')

# App name in every language
for strings in res.glob("values*/strings.xml"):
    edit(strings, r'(<string name="AppName(?:Beta)?">)[^<]*(</string>)', rf"\g<1>{NAME}\g<2>", required=False)

# Icons, notification icon, splash
for old in res.glob("drawable*/notification.webp"):
    old.unlink()
shutil.copytree(BRAND, res, dirs_exist_ok=True)
(res / "values/maxchat.xml").write_text(
    '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
    '    <color name="maxchat_icon_bg">#121314</color>\n</resources>\n')
adaptive = ('<?xml version="1.0" encoding="utf-8"?>\n'
    '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
    '    <background android:drawable="@color/maxchat_icon_bg" />\n'
    '    <foreground android:drawable="@mipmap/maxchat_foreground" />\n'
    '</adaptive-icon>\n')
for xml in res.glob("mipmap-anydpi-v26/*.xml"):
    xml.write_text(adaptive)
# every launcher alias (default and alternative icons) uses the MAX Chat icon
manifests = [main / "AndroidManifest.xml", *(src / "TMessagesProj/config").rglob("AndroidManifest*.xml")]
for m in manifests:
    edit(m, r"@mipmap/(?:ic_launcher|icon_\d_launcher)(?:_round)?\b", "@mipmap/maxchat_launcher", required=False)
(res / "mipmap-anydpi-v26/maxchat_launcher.xml").write_text(adaptive)
for styles in res.glob("values*/styles.xml"):
    edit(styles, r"@drawable/tg_splash_320", "@drawable/maxchat_splash", required=False)
# The app name always comes from the APK, never from the downloaded language pack
edit(main / "java/org/telegram/messenger/LocaleController.java",
     r"if \(BuildVars\.USE_CLOUD_STRINGS\) \{(\s*value = localizationExternal\.getByResNameOrResId)",
     r"if (BuildVars.USE_CLOUD_STRINGS && stringRes != R.string.AppName && stringRes != R.string.AppNameBeta) {\1")

# Colors: blue becomes green, dark blue-grey backgrounds become near black
def recolor(argb):
    a, r, g, b = (argb >> 24) & 255, (argb >> 16) & 255, (argb >> 8) & 255, argb & 255
    if {r, g, b} <= {0, 255}:  # pure values are usually bit masks
        return argb
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    hue = h * 360
    if not 185 <= hue <= 250 or s < 0.08:
        return argb
    if v < 0.45:
        s *= 0.15
        v *= 0.85
    elif s < 0.20:
        hue = 120
    else:
        hue = 118 + (hue - 210) * 0.2
        v *= 0.86 if s > 0.45 else 0.96
    r, g, b = (round(c * 255) for c in colorsys.hsv_to_rgb(hue / 360, s, v))
    return (a << 24) | (r << 16) | (g << 8) | b

def java_color(m):
    return "0x%08x" % recolor(int(m.group(1), 16))

def xml_color(m):
    value = m.group(1)
    full = value if len(value) == 8 else "ff" + value
    old = int(full, 16)
    new = recolor(old)
    return m.group(0) if new == old else "#%08x" % new

def theme_color(m):
    value = recolor(int(m.group(2)) & 0xffffffff)
    return m.group(1) + str(value - (1 << 32) if value >= 1 << 31 else value)

java = main / "java/org/telegram/ui"
for f in java.rglob("*.java"):
    edit(f, r"\b0[xX]([0-9a-fA-F]{8})\b", java_color, required=False)
for f in (main / "assets").glob("*.attheme"):
    text = f.read_bytes().decode("latin-1")
    f.write_bytes(re.sub(r"(?m)^([A-Za-z0-9_]+=)(-?\d+)", theme_color, text).encode("latin-1"))
for f in [*res.glob("drawable*/*.xml"), *res.glob("values*/colors.xml"), *res.glob("values*/styles.xml")]:
    edit(f, r"(?<!&)#([0-9a-fA-F]{8}|[0-9a-fA-F]{6})\b", xml_color, required=False)
print("rebrand done")
