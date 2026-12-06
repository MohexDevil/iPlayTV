#!/usr/bin/env python3
"""Integrate optional SDR OpenGL renderer and diagnostics into the pinned TV source."""
import pathlib, sys, shutil, xml.etree.ElementTree as ET
root=pathlib.Path(sys.argv[1])
base="app/src/main/java/com/chiaking/tv/"
def edit(path,pairs):
    p=root/path
    s=p.read_text(encoding="utf-8")
    for a,b in pairs:
        if s.count(a)!=1: raise RuntimeError(f"{path}: unexpected anchor {a!r}")
        s=s.replace(a,b,1)
    p.write_text(s,encoding="utf-8")
shutil.copyfile(pathlib.Path(__file__).resolve().parent.parent/"overlays/Tv5VideoView.kt",root/base/"ui/screens/stream/Tv5VideoView.kt")
edit("app/build.gradle",[('versionCode 1','versionCode 2'),('versionName "0.1.0-tv5"','versionName "0.2.0-tv5"')])
edit(base+"common/settings/Preferences.kt",[("\tvar discoveryEnabled\n", """	var tv5Upscale
		get() = sharedPreferences.getBoolean("tv5_upscale", false)
		set(value) { sharedPreferences.edit().putBoolean("tv5_upscale", value).apply() }
	var tv5FrameGen
		get() = sharedPreferences.getBoolean("tv5_fg", false)
		set(value) { sharedPreferences.edit().putBoolean("tv5_fg", value).apply() }
	var tv5ForceFg
		get() = sharedPreferences.getBoolean("tv5_force_fg", false)
		set(value) { sharedPreferences.edit().putBoolean("tv5_force_fg", value).apply() }
	var tv5Specs
		get() = sharedPreferences.getBoolean("tv5_specs", true)
		set(value) { sharedPreferences.edit().putBoolean("tv5_specs", value).apply() }

	var discoveryEnabled
""")])
edit(base+"ui/screens/settings/SettingsViewModel.kt",[("    var idrOnFec by preferenceState", """    var tv5Upscale by preferenceState({ preferences.tv5Upscale }, { preferences.tv5Upscale = it })
    var tv5FrameGen by preferenceState({ preferences.tv5FrameGen }, { preferences.tv5FrameGen = it })
    var tv5ForceFg by preferenceState({ preferences.tv5ForceFg }, { preferences.tv5ForceFg = it })
    var tv5Specs by preferenceState({ preferences.tv5Specs }, { preferences.tv5Specs = it })
    var idrOnFec by preferenceState""")])
edit(base+"ui/screens/settings/StreamSettingsPanel.kt",[("            focusRequester = fr(6), onFocus = fb(6)\n        )", """            focusRequester = fr(6), onFocus = fb(6)
        )
        TvSwitchRow(stringResource(R.string.tv5_upscale), stringResource(R.string.tv5_upscale_desc),
            viewModel.tv5Upscale, { viewModel.tv5Upscale = it }, focusRequester = fr(7), onFocus = fb(7))
        TvSwitchRow(stringResource(R.string.tv5_fg), stringResource(R.string.tv5_fg_desc),
            viewModel.tv5FrameGen, { viewModel.tv5FrameGen = it }, focusRequester = fr(8), onFocus = fb(8))
        TvSwitchRow(stringResource(R.string.tv5_force), stringResource(R.string.tv5_force_desc),
            viewModel.tv5ForceFg, { viewModel.tv5ForceFg = it }, focusRequester = fr(9), onFocus = fb(9))
        TvSwitchRow(stringResource(R.string.tv5_specs), stringResource(R.string.tv5_specs_desc),
            viewModel.tv5Specs, { viewModel.tv5Specs = it }, focusRequester = fr(10), onFocus = fb(10))""")])
edit(base+"session/StreamSession.kt",[("\tfun attachToSurfaceView(surfaceView: SurfaceView)", """	// Called on the main thread by the optional GL renderer. Identity check
	// prevents an old surface from detaching a newer renderer.
	fun attachTv5Surface(next: Surface) {
		surface = next
		session?.setSurface(next)
		session?.requestIDR()
	}
	fun detachTv5Surface(old: Surface) {
		if(surface === old) {
			surface = null
			session?.setSurface(null)
		}
	}

	fun attachToSurfaceView(surfaceView: SurfaceView)""")])
edit(base+"ui/screens/stream/StreamScreen.kt",[
("import android.view.SurfaceView","""import android.view.SurfaceView
import android.view.WindowManager
import android.os.Build
import androidx.compose.runtime.key
import androidx.compose.ui.platform.LocalContext
import androidx.compose.foundation.layout.padding
import androidx.compose.ui.graphics.Color"""),
("\tvar displayMode by remember", """	val tvContext = LocalContext.current
	val tvDisplay = (tvContext.getSystemService(android.content.Context.WINDOW_SERVICE) as WindowManager).defaultDisplay
	var graphicsStats by remember(session) { mutableStateOf("") }
	var graphicsFailed by remember(session) { mutableStateOf(false) }
	var panelMode by remember(session) { mutableStateOf(tvDisplay.mode) }
	LaunchedEffect(session) {
		while(true) { panelMode = tvDisplay.mode; delay(1000) }
	}
	val hdr = preferences.codec == Preferences.Codec.CODEC_H265_HDR
	val sourceFps = if(preferences.fps == Preferences.FPS.FPS_60) 60 else 30
	val fgAllowed = preferences.tv5FrameGen && (preferences.tv5ForceFg || panelMode.refreshRate >= sourceFps * 2 - 1)
	val useGl = !graphicsFailed && !hdr && (preferences.tv5Upscale || fgAllowed)
	var displayMode by remember"""),
("""			AndroidView(
				factory = { context ->
					SurfaceView(context).also {
						session.attachToSurfaceView(it)
					}
				},
				modifier = Modifier
					.size(vw, vh)
					.align(Alignment.Center)
			)""","""			key(useGl, fgAllowed) {
				AndroidView(
					factory = { context ->
						if(useGl) Tv5VideoView(context, vprofile.width, vprofile.height,
							preferences.tv5Upscale, fgAllowed, session::attachTv5Surface,
							session::detachTv5Surface, { graphicsStats = it }, { graphicsFailed = true })
						else SurfaceView(context).also { session.attachToSurfaceView(it) }
					},
					modifier = Modifier.size(vw, vh).align(Alignment.Center)
				)
			}"""),
("\t\tStreamHud(\n", """		if(hudVisible && preferences.tv5Specs) {
			val profile = session.connectInfo.videoProfile
			val renderer = when {
				graphicsFailed -> "GL error / direct fallback"
				hdr -> "HDR / direct"
				useGl -> if(graphicsStats.isBlank()) "OpenGL starting" else graphicsStats
				else -> "MediaCodec / direct"
			}
			val fgState = if(fgAllowed && useGl) "FG experimental" else if(preferences.tv5FrameGen) "FG inactive (display/HDR)" else "FG off"
			Text("SPECS | " + Build.MODEL + " | " + Build.SUPPORTED_ABIS.firstOrNull() +
				" | source " + profile.width + "x" + profile.height + " @ " + sourceFps +
				" | display " + panelMode.physicalWidth + "x" + panelMode.physicalHeight + " @ " +
				panelMode.refreshRate.toInt() + " Hz\\n" + renderer + " | " + fgState,
				color = Color.White, modifier = Modifier.align(Alignment.TopCenter).background(Color.Black.copy(alpha = .8f)).padding(8.dp))
		}

		StreamHud(
""")])
strings={
"tv5_upscale":("Spatial 4K (experimental)","Spatial 4K (experimental)"),
"tv5_upscale_desc":("Render to a 4K buffer with spatial sharpening; SDR only. Reconnect to apply.","Renderiza em buffer 4K com nitidez espacial; apenas SDR. Reconecte."),
"tv5_fg":("Frame Generation 2x (experimental)","Frame Generation 2x (experimental)"),
"tv5_fg_desc":("Motion-compensated interpolation: 30 to 60 or 60 to 120 on capable displays; SDR only.","Interpolação com estimativa de movimento: 30 para 60 ou 60 para 120 em telas compatíveis; apenas SDR."),
"tv5_force":("Force experimental FG","Forçar FG experimental"),
"tv5_force_desc":("Try interpolation even below target refresh rate; may drop real frames. Does not unlock display Hz.","Tenta interpolação mesmo abaixo da frequência necessária; pode perder quadros reais. Não libera Hz da tela."),
"tv5_specs":("SPECS overlay","Painel SPECS"),
"tv5_specs_desc":("Show source, display, GPU and renderer rates in the stream HUD.","Exibe fonte, tela, GPU e taxas do renderizador no HUD."),
}
for i,lang in enumerate(("values","values-pt-rBR")):
    p=root/"app/src/main/res"/lang/"strings.xml"
    s=p.read_text(encoding="utf-8")
    addition="\n".join('    <string name="'+k+'">'+v[i]+'</string>' for k,v in strings.items())
    if s.count("</resources>")!=1: raise RuntimeError("resource format")
    p.write_text(s.replace("</resources>",addition+"\n</resources>"),encoding="utf-8")
print("Graphics overlay applied.")
