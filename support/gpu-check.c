/* Draw triangles on a real offscreen EGL surface. Verify fragment output and
 * clear colour at different positions on every frame, including alternate frames.
 * No display modeset, window creation or dependency on the running desktop. */
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <time.h>
#define CHECK(a) do {if(!(a)){fprintf(stderr,"Check failed at %d: %s (egl 0x%x, gl 0x%x)\n", __LINE__,#a,eglGetError(),glGetError()); return 1;}}while(0)
static GLuint shader(GLenum type, const char *source) {
    GLint compiled = 0;
    GLuint shader=glCreateShader(type);
    glShaderSource(shader,1,&source,NULL);
    glCompileShader(shader);
    glGetShaderiv(shader,GL_COMPILE_STATUS,&compiled);
    if (!compiled) {char msg[1024]={0}; glGetShaderInfoLog(shader,sizeof(msg),NULL,msg); fprintf(stderr,"%s\n",msg); return 0;}
    return shader;
}
int main(int argc, char **argv) {
    int frames=argc==2 ? atoi(argv[1]) : 120;
    if (frames<1 || frames>2000) return 2;
    setenv("EGL_PLATFORM","surfaceless",1);
    EGLDisplay d=eglGetDisplay(EGL_DEFAULT_DISPLAY);
    CHECK(d!=EGL_NO_DISPLAY);
    CHECK(eglInitialize(d,NULL,NULL));
    CHECK(eglBindAPI(EGL_OPENGL_ES_API));
    EGLint attrs[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES2_BIT,
      EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_ALPHA_SIZE,8,EGL_NONE};
    EGLConfig cfg; EGLint num=0;
    CHECK(eglChooseConfig(d,attrs,&cfg,1,&num)&&num==1);
    EGLint size[]={EGL_WIDTH,256,EGL_HEIGHT,256,EGL_NONE};
    EGLSurface surf=eglCreatePbufferSurface(d,cfg,size);
    CHECK(surf!=EGL_NO_SURFACE);
    EGLint ctxAttrs[]={EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE};
    EGLContext ctx=eglCreateContext(d,cfg,EGL_NO_CONTEXT,ctxAttrs);
    CHECK(ctx!=EGL_NO_CONTEXT && eglMakeCurrent(d,surf,surf,ctx));
    const char *vendor=(const char*)glGetString(GL_VENDOR);
    const char *gpu=(const char*)glGetString(GL_RENDERER);
    printf("%s / %s / %s\n",vendor,gpu,glGetString(GL_VERSION));
    CHECK(vendor && gpu && strstr(vendor,"freedreno") && strstr(gpu,"620"));
    GLuint vs=shader(GL_VERTEX_SHADER,"attribute vec2 pos;void main(){gl_Position=vec4(pos,0.,1.);}");
    GLuint fs=shader(GL_FRAGMENT_SHADER,"precision mediump float;uniform vec4 color;void main(){gl_FragColor=color;}");
    CHECK(vs && fs);
    GLuint program=glCreateProgram();
    glAttachShader(program,vs); glAttachShader(program,fs);
    glBindAttribLocation(program,0,"pos"); glLinkProgram(program);
    GLint ok=0; glGetProgramiv(program,GL_LINK_STATUS,&ok); CHECK(ok);
    glUseProgram(program);
    GLfloat xy[]={-.8f,-.8f, .8f,-.8f, 0,.8f};
    glViewport(0,0,256,256);
    glVertexAttribPointer(0,2,GL_FLOAT,GL_FALSE,0,xy); glEnableVertexAttribArray(0);
    GLint loc=glGetUniformLocation(program,"color"); CHECK(loc>=0);
    glDisable(GL_DITHER);
    for(int i=0;i<frames;i++){
        unsigned char center[4]={0}, edge[4]={0};
        glClearColor(0,0,1,1); glClear(GL_COLOR_BUFFER_BIT);
        glUniform4f(loc,(float)(i&1),(float)(1-(i&1)),0,1);
        glDrawArrays(GL_TRIANGLES,0,3);
        glReadPixels(128,128,1,1,GL_RGBA,GL_UNSIGNED_BYTE,center);
        glReadPixels(3,251,1,1,GL_RGBA,GL_UNSIGNED_BYTE,edge);
        CHECK(glGetError()==GL_NO_ERROR);
        CHECK(center[0]==(i&1)*255 && center[1]==(1-(i&1))*255 && center[2]==0 && center[3]==255);
        CHECK(edge[0]==0 && edge[1]==0 && edge[2]==255 && edge[3]==255);
    }
    glFinish();
    printf("PASS: %d GPU frames, %d verified pixel reads\n",frames,frames*2);
    eglMakeCurrent(d,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
    eglDestroyContext(d,ctx); eglDestroySurface(d,surf); eglTerminate(d);
    return 0;
}
