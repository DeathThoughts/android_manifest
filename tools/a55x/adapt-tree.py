#!/usr/bin/env python3
"""Adapt the pinned OrangeFox A55 tree to AERA 16 without modifying upstream."""
import argparse, pathlib, re, subprocess, hashlib, json
P=pathlib.Path
PIN="74c527ad31fbee259b0f8102dc07ab8dbe4007bf"
def git(tree,*args):
    return subprocess.check_output(["git","-C",str(tree),*args],text=True).strip()
def require(value,message):
    if not value: raise RuntimeError(message)
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def adapt(tree,bridge):
    require(git(tree,"rev-parse","HEAD")==PIN,"unexpected OrangeFox revision")
    require(not git(tree,"status","--porcelain"),"device tree must be clean")
    board=tree/"BoardConfig.mk"
    config=bridge.read_text()
    original=board.read_text()
    # Translate only flags supported by the checked-out AERA configuration bridge.
    mappings={legacy:"AERA_"+public for public,legacy in re.findall(r"\$\(call aera-map-config,([A-Z0-9_]+),((?:TW|TWRP|OF)_[A-Z0-9_]+)\)",config)}
    for prefix in ("tw","twrp","of"):
        match=re.search(r"(?m)^aera-legacy-"+prefix+r"-options\s*:=\s*\\\n((?:[^\n]*\\\n)*[^\n]+)",config)
        require(match is not None,"missing legacy config group "+prefix)
        for token in re.findall(r"\b[A-Z][A-Z0-9_]+\b",match[1]):
            mappings[prefix.upper()+"_"+token]="AERA_"+token
    mappings["TW_ENABLE_FS_COMPRESSION"]="AERA_ENABLE_FS_COMPRESSION"
    # No other board values or firmware metadata are edited.
    translated=[]
    retained=[]
    def rename(m):
        key=m[1]
        if key in mappings:
            translated.append((key,mappings[key]));return mappings[key]+m[2]
        retained.append(key);return m[0]
    result=re.sub(r"(?m)^((?:TW|TWRP|OF)_[A-Z0-9_]+)([ \t]*(?:\+?=|:=|\?=))",rename,original)
    # AERA's native UI does not need the old app, nor third-party root assets.
    # Keep the original vendor boot Zstd packaging and stock crypto services.
    extra="""
# AERA experimental device bring-up. Original OrangeFox attribution retained.
AERA_BUILD_TYPE := Alpha
AERA_BUILD_STATUS := Unofficial
AERA_DEVICE_MODEL := Galaxy A55 5G
AERA_AB_DEVICE := 1
AERA_VIRTUAL_AB_DEVICE := 1
AERA_VENDOR_BOOT_RECOVERY := 1
AERA_NO_REFLASH_CURRENT_RECOVERY := 1
AERA_VANILLA_BUILD := 1
AERA_INCLUDE_CRYPTO_FBE := true
AERA_UI_ADAPTIVE_RESOLUTION := true
AERA_SCREEN_W := 1080
AERA_SCREEN_H := 2340
AERA_STATUS_H := 109
AERA_STATUS_INDENT_LEFT := 64
AERA_STATUS_INDENT_RIGHT := 64
AERA_DEFAULT_KEYMASTER_VERSION := 4.1
AERA_DONT_PATCH_ENCRYPTED_DEVICE := 1
AERA_ALLOW_EARLY_SETTINGS_LOAD := 0
AERA_ENABLE_ROOT_MANAGER := 0
AERA_ENABLE_MOBILE_DATA := 0
AERA_SUPPORT_FINGERPRINT := 0
AERA_ENABLE_FRP_WIPE := 0
AERA_ENABLE_EFISP := 0
AERA_ENABLE_ABL_PRESERVATION := 0
BUILD_BROKEN_PLUGIN_VALIDATION := soong-libaosprecovery_defaults soong-libguitwrp_defaults soong-libminuitwrp_defaults soong-vold_defaults
"""
    for key in re.findall(r"(?m)^([A-Z0-9_]+)\s*:=",extra):
        require(not re.search(r"(?m)^"+key+r"\s*(?::=|\+=|=)",result),"duplicate "+key)
    board.write_text(result.rstrip()+"\n"+extra)
    # OrangeFox's shell hook has hard-coded fox_12.1 paths and installer flags.
    # Replace it with a no-op: all supported settings are in BoardConfig now.
    setup=tree/"vendorsetup.sh"
    old=setup.read_text()
    header=old.split('FDEVICE=',1)[0]
    require("Copyright" in header and "FDEVICE=" in old,"unknown vendorsetup layout")
    setup.write_text(header+"# AERA uses BoardConfig.mk; no OrangeFox-specific environment exports.\n")
    # Keep product names, add build variants like the upstream AERA device tree.
    products=tree/"AndroidProducts.mk"
    s=products.read_text()
    require(s.count("twrp_a55x-eng")==1,"unexpected lunch definition")
    products.write_text(s.replace("    twrp_a55x-eng","    twrp_a55x-user \\\n    twrp_a55x-userdebug \\\n    twrp_a55x-eng").rstrip()+"\n")
    protected=["recovery.fstab","prebuilt/fstab.s5e8845","vendor_ramdisk/build.mk","vendor_ramdisk/platform.mk","device.mk","twrp_a55x.mk","boot_control/BootControlBridge.cpp","boot_control/FirmwareSync.cpp","weaver_bridge/WeaverBridge.cpp"]
    unchanged={name:digest(tree/name) for name in protected}
    for name,h in unchanged.items():
        require(git(tree,"diff","--name-only","--",name)=="","unexpected change "+name)
    for expected in ("BOARD_BOOT_HEADER_VERSION := 4","BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE := 67108864","BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT := true","BOARD_CUSTOM_BOOTIMG_MK := $(DEVICE_PATH)/vendor_ramdisk/build.mk","TARGET_NO_RECOVERY := true"):
        require(expected in result, "missing hardware invariant "+expected)
    require("AERA_INCLUDE_CRYPTO := true" in result and "AERA_INCLUDE_FBE_METADATA_DECRYPT := true" in result,"crypto mapping failed")
    require("AERA_LOAD_VENDOR_BOOT_MODULES := true" in result,"module mapping failed")
    require("AERA_NO_REFLASH_CURRENT_RECOVERY := 1" in extra,"automatic reflash not disabled")
    subprocess.run(["bash","-n",str(setup)],check=True)
    return {"source":PIN,"translated":translated,"unmapped_legacy_flags":retained,"protected_sha256":unchanged,"status":"static adaptation only; no boot or flash validation"}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("tree",type=P);p.add_argument("bridge",type=P);p.add_argument("--report",type=P,required=True);a=p.parse_args()
    report=adapt(a.tree,a.bridge);a.report.write_text(json.dumps(report,indent=2)+"\n");print(json.dumps(report,indent=2))
