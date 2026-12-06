#!/usr/bin/env python3
"""Apply iPlayTV 5 changes to the pinned Chiaki TV source checkout.
The original upstream license (AGPL-3.0-only with OpenSSL exception) applies.
PSN retry design adapted from MohexDevil/iPlay5 psn-remote-play.
"""
import pathlib
import sys
import xml.etree.ElementTree as ET

root = pathlib.Path(sys.argv[1])
def edit(path, pairs):
    p = root / path
    text = p.read_text(encoding="utf-8")
    for old, new in pairs:
        if text.count(old) != 1:
            raise RuntimeError(f"{path}: expected exactly one match for {old!r}")
        text = text.replace(old, new, 1)
    p.write_text(text, encoding="utf-8")

edit("app/build.gradle", [
    ('applicationId "com.chiaking.tv"', 'applicationId "com.mohexdevil.iplaytv5"'),
    ('versionCode 38', 'versionCode 1'),
    ('versionName "1.28.1-tv"', 'versionName "0.1.0-tv5"'),
])
for lang in ("values", "values-nl"):
    p = root / "app/src/main/res" / lang / "strings.xml"
    s = p.read_text(encoding="utf-8")
    import re
    s, n = re.subn(r'(<string name="app_name">)[^<]*(</string>)', r'\g<1>iPlayTV 5\g<2>', s)
    if n != 1:
        raise RuntimeError(f"{p}: app_name missing")
    p.write_text(s, encoding="utf-8")

edit("app/src/main/java/com/metallic/chiaki/lib/Chiaki.kt", [
    ("external fun holepunchSessionCreate(result: CreateResult, token: String, duid: String, ps5: Boolean)", "external fun holepunchSessionCreate(result: CreateResult, token: String, duid: String, ps5: Boolean, forcePortGuessing: Boolean)"),
    ("fun createSession(token: String, duid: String, ps5: Boolean): SessionCreateResult", "fun createSession(token: String, duid: String, ps5: Boolean, forcePortGuessing: Boolean = false): SessionCreateResult"),
    ("ChiakiNative.holepunchSessionCreate(result, token, duid, ps5)", "ChiakiNative.holepunchSessionCreate(result, token, duid, ps5, forcePortGuessing)"),
])
edit("native/jni/chiaki-jni.c", [
    ("JNI_FCN(holepunchSessionCreate)(JNIEnv *env, jobject obj, jobject result, jstring token_java, jstring duid_java, jboolean ps5)", "JNI_FCN(holepunchSessionCreate)(JNIEnv *env, jobject obj, jobject result, jstring token_java, jstring duid_java, jboolean ps5, jboolean force_port_guessing)"),
    ("uint8_t duid_bytes[32];", "uint8_t duid_bytes[32] = {0};"),
    ("err = chiaki_holepunch_upnp_discover(session);", 'chiaki_holepunch_session_force_port_guessing(session, force_port_guessing == JNI_TRUE);\n\tCHIAKI_LOGI(&global_log, "iPlayTV5: PSN setup; forced port guessing=%d", (int)force_port_guessing);\n\tCHIAKI_LOGI(&global_log, "iPlayTV5: UPnP discovery");\n\terr = chiaki_holepunch_upnp_discover(session);'),
    ("err = chiaki_holepunch_session_create(session);", 'CHIAKI_LOGI(&global_log, "iPlayTV5: PSN session creation");\n\terr = chiaki_holepunch_session_create(session);'),
    ("err = holepunch_session_create_offer(session);", 'CHIAKI_LOGI(&global_log, "iPlayTV5: control offer");\n\terr = holepunch_session_create_offer(session);'),
    ("err = chiaki_holepunch_session_start(session, duid_bytes, console_type);", 'CHIAKI_LOGI(&global_log, "iPlayTV5: PSN session start");\n\terr = chiaki_holepunch_session_start(session, duid_bytes, console_type);'),
    ("err = chiaki_holepunch_session_punch_hole(session, CHIAKI_HOLEPUNCH_PORT_TYPE_CTRL);", 'CHIAKI_LOGI(&global_log, "iPlayTV5: control hole punch");\n\terr = chiaki_holepunch_session_punch_hole(session, CHIAKI_HOLEPUNCH_PORT_TYPE_CTRL);'),
])
edit("app/src/main/java/com/chiaking/tv/connect/RemoteConnectController.kt", [
    ("val result = withContext(Dispatchers.IO) {\n\t\t\t\t\tHolepunch.createSession(token, device.duid, device.isPS5).also {", "var result = withContext(Dispatchers.IO) {\n\t\t\t\t\tHolepunch.createSession(token, device.duid, device.isPS5).also {"),
    ("\t\t\t\tif(!result.errorCode.isSuccess)\n", """				// Pinned ChiakiErrorCode values: NETWORK=6, CONNECTION_REFUSED=7,
				// HOST_DOWN=8, HOST_UNREACH=9, DISCONNECTED=10, TIMEOUT=15.
				// First try the upstream default; one fresh session with forced port
				// guessing on a transport failure only. Never retry authentication errors.
				if(!result.errorCode.isSuccess && result.errorCode.value in setOf(6, 7, 8, 9, 10, 15))
				{
					Log.i(TAG, "iPlayTV5: network failure code=" + result.errorCode.value + "; trying alternate NAT traversal")
					connectingText = context.getString(R.string.remote_retry_alternate)
					delay(2000L)
					result = withContext(Dispatchers.IO) {
						Holepunch.createSession(token, device.duid, device.isPS5, forcePortGuessing = true).also {
							holepunchPtr = it.ptr
						}
					}
				}
				if(!result.errorCode.isSuccess)
"""),
])
# English fallback plus focused Brazilian Portuguese translation.
edit("app/src/main/res/values/strings.xml", [
    ("</resources>", '\t<string name="remote_retry_alternate">Trying alternate PSN network route…</string>\n</resources>'),
])
translations = {
    "app_name": "iPlayTV 5", "settings": "Configurações", "local": "Local",
    "register_console": "Cadastrar console", "add_manual_host": "Adicionar IP manual",
    "refresh_psn_consoles": "Atualizar consoles PSN", "remote_play": "Uso remoto",
    "ready": "Disponível", "remote_host_label": "Remoto",
    "psn_login_title": "Entrar na PSN", "psn_sign_in": "Entrar",
    "psn_add_account": "Adicionar conta", "psn_accounts": "Contas PSN",
    "psn_account": "Conta PSN", "psn_manual_entry": "Entrada manual",
    "psn_show_qr": "Voltar ao QR Code", "psn_phone_instructions": "Escaneie com o celular na mesma rede. Entre na PSN e cole a URL de redirecionamento.",
    "remote_linking_with": "Conectando a %1$s pela PSN…",
    "remote_refreshing_token": "Atualizando sessão PSN…",
    "remote_creating_session": "Criando sessão remota com %1$s…",
    "remote_psn_required": "Entre na PSN primeiro",
    "remote_account_missing": "Conta PSN ausente. Entre novamente.",
    "remote_connect_failed": "Falha na conexão remota: %1$s",
    "remote_data_connecting": "Estabelecendo conexão de dados…",
    "remote_data_connected": "Conexão de dados estabelecida",
    "remote_retry_alternate": "Tentando rota alternativa pela PSN…",
}
resources = ET.Element("resources")
for key, value in translations.items():
    ET.SubElement(resources, "string", {"name": key}).text = value
p = root / "app/src/main/res/values-pt-rBR/strings.xml"
p.parent.mkdir(parents=True, exist_ok=True)
if p.exists():
    raise RuntimeError("Portuguese resources already exist; review before overriding")
ET.indent(resources)
ET.ElementTree(resources).write(p, encoding="utf-8", xml_declaration=True)
print("iPlayTV 5 overlay applied: separate application ID, PSN fallback and partial pt-BR.")
