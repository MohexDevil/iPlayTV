// SPDX-License-Identifier: LicenseRef-AGPL-3.0-only-OpenSSL
package com.chiaking.tv.ui.screens.stream

import android.content.Context
import android.graphics.SurfaceTexture
import android.opengl.GLES11Ext
import android.opengl.GLES20 as G
import android.opengl.GLSurfaceView
import android.view.Surface
import android.view.SurfaceHolder
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicBoolean
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10

/** Experimental SDR renderer. Motion search is deliberately simpler than iPlay5 Metal. */
internal class Tv5VideoView(
    context: Context, private val sw: Int, private val sh: Int,
    private val upscale: Boolean, private val interpolate: Boolean,
    private val attach: (Surface) -> Unit, private val detach: (Surface) -> Unit,
    private val report: (String) -> Unit, private val failed: () -> Unit
) : GLSurfaceView(context) {
    private var alive = true
    private var decoderSurface: Surface? = null
    private var decoderTexture: SurfaceTexture? = null
    private val pending = AtomicBoolean(false)
    private val rendererImpl = VideoRenderer()
    init {
        setEGLContextClientVersion(2)
        setRenderer(rendererImpl)
        renderMode = RENDERMODE_CONTINUOUSLY
        if (upscale) holder.setFixedSize(3840, 2160)
    }
    override fun surfaceCreated(holder: SurfaceHolder) {
        alive = true
        super.surfaceCreated(holder)
    }
    override fun surfaceDestroyed(holder: SurfaceHolder) {
        alive = false
        decoderSurface?.let { detach(it); it.release() }
        decoderSurface = null
        super.surfaceDestroyed(holder)
        decoderTexture?.release()
        decoderTexture = null
    }
    private inner class VideoRenderer : Renderer {
        private val quad = ByteBuffer.allocateDirect(16 * 4).order(ByteOrder.nativeOrder()).asFloatBuffer().apply {
            put(floatArrayOf(-1f,-1f,0f,0f, 1f,-1f,1f,0f, -1f,1f,0f,1f, 1f,1f,1f,1f)); position(0)
        }
        private val matrix = FloatArray(16)
        private var st: SurfaceTexture? = null
        private var ext = 0
        private var copy = 0
        private var motion = 0
        private var output = 0
        private var fb = 0
        private var tex = IntArray(3)
        private var index = 0
        private var count = 0
        private var midpointPending = false
        private var ow = 0
        private var oh = 0
        private var decoded = 0
        private var generated = 0
        private var submitted = 0
        private var last = System.nanoTime()
        private var gpu = ""
        private var broken = false
        private val mw = 120
        private val mh = 68
        override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
            try {
                broken = false; count = 0; midpointPending = false; pending.set(false)
                gpu = G.glGetString(G.GL_RENDERER) ?: "GPU"
                copy = program(COPY)
                motion = if(interpolate) program(MOTION) else 0
                output = program(OUTPUT)
                val ids = IntArray(1)
                G.glGenFramebuffers(1, ids, 0); fb = ids[0]
                G.glGenTextures(1, ids, 0); ext = ids[0]
                G.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES, ext)
                params(GLES11Ext.GL_TEXTURE_EXTERNAL_OES)
                G.glGenTextures(3, tex, 0)
                for(i in 0..2) {
                    G.glBindTexture(G.GL_TEXTURE_2D, tex[i]); params(G.GL_TEXTURE_2D)
                    G.glTexImage2D(G.GL_TEXTURE_2D,0,G.GL_RGBA,if(i==2) mw else sw,if(i==2) mh else sh,0,G.GL_RGBA,G.GL_UNSIGNED_BYTE,null)
                    target(tex[i], if(i==2) mw else sw, if(i==2) mh else sh)
                }
                G.glBindFramebuffer(G.GL_FRAMEBUFFER,0)
                check(G.glGetError()==G.GL_NO_ERROR)
                val input = SurfaceTexture(ext)
                input.setDefaultBufferSize(sw,sh)
                input.setOnFrameAvailableListener { pending.set(true) }
                st = input
                val s = Surface(input)
                post {
                    if (!alive) { s.release(); input.release() }
                    else {
                        decoderSurface?.let { detach(it); it.release() }
                        decoderTexture?.release()
                        decoderTexture = input; decoderSurface = s; attach(s)
                    }
                }
            } catch(e: Exception) { fail(e) }
        }
        override fun onSurfaceChanged(gl: GL10?, width: Int, height: Int) { ow=width; oh=height }
        override fun onDrawFrame(gl: GL10?) {
            if(broken || ow==0 || oh==0) return
            try {
                var fresh = false
                if(midpointPending) {
                    // Preserve temporal order: midpoint then its newer real frame.
                    midpointPending = false
                    drawOutput(false)
                    submitted++
                } else if(pending.getAndSet(false) && st != null) {
                    st!!.updateTexImage(); st!!.getTransformMatrix(matrix)
                    index = 1-index
                    target(tex[index],sw,sh)
                    use(copy)
                    bind(copy,"src",ext,0,GLES11Ext.GL_TEXTURE_EXTERNAL_OES)
                    G.glUniformMatrix4fv(G.glGetUniformLocation(copy,"transform"),1,false,matrix,0)
                    draw()
                    decoded++; count++; fresh=true
                    if(interpolate && count>1) {
                        target(tex[2],mw,mh); use(motion)
                        bind(motion,"prev",tex[1-index],0); bind(motion,"curr",tex[index],1)
                        draw()
                        drawOutput(true); generated++; submitted++; midpointPending=true
                    } else { drawOutput(false); submitted++ }
                } else if(count>0) drawOutput(false)
                else { G.glBindFramebuffer(G.GL_FRAMEBUFFER,0); G.glClearColor(0f,0f,0f,1f); G.glClear(G.GL_COLOR_BUFFER_BIT) }
                val now=System.nanoTime()
                if(now-last>=1000000000L) {
                    val dt=(now-last)/1e9
                    val s="$gpu | buffer ${ow}x${oh} | real ${(decoded/dt).toInt()} | FG ${(generated/dt).toInt()} | submitted ${(submitted/dt).toInt()} fps"
                    decoded=0; generated=0; submitted=0; last=now
                    post { if(alive) report(s) }
                }
                if(fresh) check(G.glGetError()==G.GL_NO_ERROR)
            } catch(e: Exception) { fail(e) }
        }
        private fun fail(e: Exception) {
            broken=true
            android.util.Log.e("iPlayTV5","Experimental renderer failed",e)
            post { if(alive) failed() }
        }
        private fun drawOutput(mid: Boolean) {
            G.glBindFramebuffer(G.GL_FRAMEBUFFER,0); G.glViewport(0,0,ow,oh)
            use(output); bind(output,"prev",tex[1-index],0); bind(output,"curr",tex[index],1); bind(output,"field",tex[2],2)
            G.glUniform1f(G.glGetUniformLocation(output,"mid"),if(mid) 1f else 0f)
            G.glUniform1f(G.glGetUniformLocation(output,"sharp"),if(upscale) 0.18f else 0f)
            G.glUniform2f(G.glGetUniformLocation(output,"pixel"),1f/sw,1f/sh)
            draw()
        }
        private fun target(t:Int,w:Int,h:Int) {
            G.glBindFramebuffer(G.GL_FRAMEBUFFER,fb)
            G.glFramebufferTexture2D(G.GL_FRAMEBUFFER,G.GL_COLOR_ATTACHMENT0,G.GL_TEXTURE_2D,t,0)
            check(G.glCheckFramebufferStatus(G.GL_FRAMEBUFFER)==G.GL_FRAMEBUFFER_COMPLETE)
            G.glViewport(0,0,w,h)
        }
        private fun params(t:Int) {
            G.glTexParameteri(t,G.GL_TEXTURE_MIN_FILTER,G.GL_LINEAR); G.glTexParameteri(t,G.GL_TEXTURE_MAG_FILTER,G.GL_LINEAR)
            G.glTexParameteri(t,G.GL_TEXTURE_WRAP_S,G.GL_CLAMP_TO_EDGE); G.glTexParameteri(t,G.GL_TEXTURE_WRAP_T,G.GL_CLAMP_TO_EDGE)
        }
        private fun use(p:Int) {
            G.glUseProgram(p)
            quad.position(0); G.glEnableVertexAttribArray(0); G.glVertexAttribPointer(0,2,G.GL_FLOAT,false,16,quad)
            quad.position(2); G.glEnableVertexAttribArray(1); G.glVertexAttribPointer(1,2,G.GL_FLOAT,false,16,quad)
        }
        private fun bind(p:Int,n:String,t:Int,slot:Int,target:Int=G.GL_TEXTURE_2D) {
            G.glActiveTexture(G.GL_TEXTURE0+slot); G.glBindTexture(target,t)
            G.glUniform1i(G.glGetUniformLocation(p,n),slot)
        }
        private fun draw()=G.glDrawArrays(G.GL_TRIANGLE_STRIP,0,4)
        private fun program(fragment:String):Int {
            fun shader(type:Int,src:String):Int {
                val id=G.glCreateShader(type); G.glShaderSource(id,src); G.glCompileShader(id)
                val ok=IntArray(1); G.glGetShaderiv(id,G.GL_COMPILE_STATUS,ok,0)
                check(ok[0]!=0){G.glGetShaderInfoLog(id)}; return id
            }
            val v=shader(G.GL_VERTEX_SHADER,VERT); val f=shader(G.GL_FRAGMENT_SHADER,fragment)
            val p=G.glCreateProgram(); G.glAttachShader(p,v); G.glAttachShader(p,f)
            G.glBindAttribLocation(p,0,"position"); G.glBindAttribLocation(p,1,"uvIn"); G.glLinkProgram(p)
            G.glDeleteShader(v); G.glDeleteShader(f)
            val ok=IntArray(1); G.glGetProgramiv(p,G.GL_LINK_STATUS,ok,0); check(ok[0]!=0){G.glGetProgramInfoLog(p)}
            return p
        }
    }
    companion object {
        private const val VERT = """attribute vec2 position; attribute vec2 uvIn; varying vec2 uv;
            void main(){uv=uvIn;gl_Position=vec4(position,0.,1.);}"""
        private const val COPY = """#extension GL_OES_EGL_image_external : require
            precision mediump float; varying vec2 uv; uniform samplerExternalOES src; uniform mat4 transform;
            void main(){gl_FragColor=texture2D(src,(transform*vec4(uv,0.,1.)).xy);}"""
        // Symmetric local block matching on a small motion field. Encode the displacement and
        // confidence in RGBA8. Not an exact port of the original Metal optical-flow engine.
        private const val MOTION = """precision highp float; varying vec2 uv; uniform sampler2D prev,curr;
            float lum(vec3 c){return dot(c,vec3(.299,.587,.114));}
            void main(){float best=100.;vec2 dBest=vec2(0.);vec2 stepUV=vec2(.0075,.013333);
            for(int y=-2;y<=2;y++){for(int x=-2;x<=2;x++){
            vec2 d=vec2(float(x),float(y))*stepUV;
            float cost=.008*(abs(float(x))+abs(float(y)));
            for(int j=-1;j<=1;j++){for(int i=-1;i<=1;i++){
            vec2 q=uv+vec2(float(i),float(j))*stepUV;
            cost+=abs(lum(texture2D(prev,q-d).rgb)-lum(texture2D(curr,q+d).rgb));}}
            if(cost<best){best=cost;dBest=d;}}}
            gl_FragColor=vec4(dBest/(4.*stepUV)+.5,clamp(1.-best/2.,0.,1.),1.);}"""
        private const val OUTPUT = """precision highp float; varying vec2 uv; uniform sampler2D prev,curr,field;
            uniform float mid,sharp; uniform vec2 pixel;
            vec3 picture(vec2 q){if(mid<.5)return texture2D(curr,q).rgb;
            vec3 m=texture2D(field,q).rgb; vec2 d=(m.xy-.5)*vec2(.03,.053332);
            vec3 a=texture2D(prev,q-d).rgb,b=texture2D(curr,q+d).rgb;
            return mix(texture2D(curr,q).rgb,mix(a,b,.5),m.z);}
            void main(){vec3 c=picture(uv);
            if(sharp>0.){vec3 n=(picture(uv+vec2(pixel.x,0.))+picture(uv-vec2(pixel.x,0.))+picture(uv+vec2(0.,pixel.y))+picture(uv-vec2(0.,pixel.y)))*.25;
            c=clamp(c+sharp*(c-n),0.,1.);}
            gl_FragColor=vec4(c,1.);}"""
    }
}
