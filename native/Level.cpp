// Maya 2026 VP2. A display-referred Unreal viewport behind native rig controls.
#include <windows.h>
#include <maya/MFnPlugin.h>
#include <maya/MPxCommand.h>
#include <maya/MArgList.h>
#include <maya/MViewport2Renderer.h>
#include <maya/MShaderManager.h>
#include <maya/MTextureManager.h>
#include <maya/MGlobal.h>
#include <vector>
#include <memory>
#include <string>
#include <cstring>
#if defined(LUV24_SHARED)
#include "Vp2Shared.h"
#define LUV_OVERRIDE "dualViewGpuOverride"
#define LUV_COMMAND "dualViewGpuFeed"
#define LUV_TEX "dualViewSharedTex_"
#define LUV_UI "DualView - Direct Level and Rig"
#else
#define LUV_OVERRIDE "dualViewLevelOverride"
#define LUV_COMMAND "dualViewLevelFeed"
#define LUV_TEX "dualViewLevelTex_"
#define LUV_UI "DualView - Level and Rig"
#endif
using namespace MHWRender;
namespace {
constexpr size_t MaxBytes=4096u*2304*4;
MString directory;
struct Source {
#if defined(LUV24_SHARED)
    Vp2Shared bridge;
    static constexpr DWORD access=FILE_MAP_READ|FILE_MAP_WRITE;
#else
    static constexpr DWORD access=FILE_MAP_READ;
#endif
    const unsigned char *mem=nullptr;
    std::string name;
    int x=0,y=0,w=0,h=0;
    unsigned last=0;
    ~Source(){close();}
    void close(){
#if defined(LUV24_SHARED)
        bridge.reset(mem);
#endif
        if(mem) UnmapViewOfFile(mem);
        mem=nullptr; name.clear();last=0;
    }
    bool set(const std::string &s,int l,int t,int width,int height){
        const std::string prefix="Local\\DualViewFrame_";
        if(s.size()!=prefix.size()+32||s.compare(0,prefix.size(),prefix)||
           s.find_first_not_of("0123456789abcdef",prefix.size())!=std::string::npos)return false;
        if(l<0||t<0||l>4096||t>2304||width<=0||height<=0||width>4096-l||height>2304-t)return false;
        if(s!=name){
            HANDLE m=OpenFileMappingA(access,FALSE,s.c_str());
            if(!m)return false;
        size_t size=128+MaxBytes;
        auto* data=(const unsigned char*)MapViewOfFile(m,access,0,0,size);
            CloseHandle(m);
            if(!data)return false;
            close();mem=data;name=s;
        }
        if(x!=l||y!=t||w!=width||h!=height){
#if defined(LUV24_SHARED)
            bridge.reset(mem);
#endif
            last=0;
        }
        x=l;y=t;w=width;h=height;
        return true;
    }
    bool copy(std::vector<unsigned char>& dst){
        if(!mem)return false;
        const volatile unsigned* meta=(const volatile unsigned*)(mem+64);
        const unsigned seq=meta[0];
        if((seq&1)||seq==last||!seq)return false;
        MemoryBarrier();
        const unsigned cols=meta[1],rows=meta[2];
#if defined(LUV24_SHARED)
        if(meta[10]==unsigned(-2))return false;
        const volatile LONG* req=(const volatile LONG*)mem;
        if(meta[10]==unsigned(-1) && (req[3]!=x || req[4]!=y || req[5]!=w || req[6]!=h))return false;
#endif
        if(cols>4096||rows>2304||cols<unsigned(x+w)||rows<unsigned(y+h)||meta[3]!=1)return false;
        dst.resize(size_t(w)*h*4);
        for(int i=0;i<h;++i)
            std::memcpy(&dst[size_t(i)*w*4],mem+128+4*(size_t(y+i)*cols+x),size_t(w)*4);
        MemoryBarrier();
        if(meta[0]!=seq)return false;
        last=seq;
        return true;
    }
};
class Image final:public MQuadRender {
public:
    Image():MQuadRender("dualViewBackground"){}
    Source src;
    MTexture* tex=nullptr;
    MShaderInstance* shaderObj=nullptr;
    unsigned tw=0,th=0,serial=0,uploads=0;
    bool failed=false;
    std::vector<unsigned char> bytes;
    MClearOperation& clearOperation() override{
        mClearOperation.setMask(MClearOperation::kClearAll);
        return mClearOperation;
    }
    const MShaderInstance* shader() override{return shaderObj;}
    void release(){
        auto* r=MRenderer::theRenderer();
        if(r && shaderObj && r->getShaderManager())r->getShaderManager()->releaseShader(shaderObj);
        shaderObj=nullptr;
        if(r&&tex&&r->getTextureManager())r->getTextureManager()->releaseTexture(tex);
        tex=nullptr;tw=th=0;src.close();bytes.clear();
    }
    bool update(){
        auto* r=MRenderer::theRenderer();
        if(!r||!src.mem||failed)return false;
        auto* sm=r->getShaderManager();
        auto* tm=r->getTextureManager();
        if(!tm||!sm)return false;
        if(!shaderObj){
            const bool gl=(r->drawAPI() & kOpenGLCoreProfile)!=0;
            MString file=directory+(gl?"/dualViewLevel.ogsfx":"/dualViewLevel.fx");
            shaderObj=sm->getEffectsFileShader(file,"Main");
            if(!shaderObj){failed=true; MGlobal::displayError("DualView: shader load failed "+file);return false;}
        }
#if defined(LUV24_SHARED)
        if (r->drawAPI()==kDirectX11 && tex && tw==unsigned(src.w) && th==unsigned(src.h))
            src.bridge.poll(src.mem,tex,tw,th,src.x,src.y,src.last,uploads);
#endif
        if(src.copy(bytes)){
            if(!tex||tw!=unsigned(src.w)||th!=unsigned(src.h)){
                MTextureDescription d;d.setToDefault2DTexture();
                d.fWidth=src.w;d.fHeight=src.h;d.fDepth=1;
                d.fFormat=kB8G8R8A8;d.fBytesPerRow=src.w*4;d.fBytesPerSlice=src.h*d.fBytesPerRow;
                MTexture* fresh=tm->acquireTexture(MString(LUV_TEX)+int(++serial),d,bytes.data(),false);
                if(!fresh)return false;
                MTextureAssignment a;a.texture=fresh;
                if(!shaderObj->setParameter("levelImage",a)){tm->releaseTexture(fresh);failed=true;return false;}
                if(tex)tm->releaseTexture(tex);
                tex=fresh;tw=src.w;th=src.h;
            }else tex->update(bytes.data(),false,src.w*4);
            ++uploads;
#if defined(LUV24_SHARED)
            if(r->drawAPI()==kDirectX11)src.bridge.start(src.mem);
#endif
        }
        return tex!=nullptr;
    }
};
class Tools final:public MSceneRender{
public:
    Tools():MSceneRender("dualViewTools"){}
    bool active=false;
    MClearOperation& clearOperation() override{
        mClearOperation.setMask(active?MClearOperation::kClearDepth|MClearOperation::kClearStencil:MClearOperation::kClearAll);
        return mClearOperation;
    }
    MObjectTypeExclusions objectTypeExclusions() override{return MObjectTypeExclusions(getObjectTypeExclusions());}
    MUint64 getObjectTypeExclusions() override{return active?MUint64(kExcludeMeshes):MUint64(0);}
};
class Override final:public MRenderOverride{
public:
    Image image;Tools tools;MHUDRender hud;MPresentTarget present;
    MString panel;int index=0;
    Override():MRenderOverride(LUV_OVERRIDE),present("dualViewShow"){}
    MString uiName() const override{return LUV_UI;}
    DrawAPI supportedDrawAPIs() const override{return DrawAPI(kDirectX11|kOpenGLCoreProfile);}
    MStatus setup(const MString& dest) override{
        tools.active=(panel==dest)&&image.update();return MS::kSuccess;
    }
    MStatus cleanup() override{return MS::kSuccess;}
    bool startOperationIterator() override{index=tools.active?0:1;return true;}
    bool nextRenderOperation() override{return ++index<4;}
    MRenderOperation* renderOperation() override{
        switch(index){case 0:return &image;case 1:return &tools;case 2:return &hud;case 3:return &present;default:return nullptr;}
    }
};
std::unique_ptr<Override> view;
class Feed final:public MPxCommand{
public:
    static void* create(){return new Feed;}
    MStatus doIt(const MArgList& a) override{
        if(!view)return MS::kFailure;
        auto& im=view->image;
        if(!a.length()){setResult(im.failed?-1:int(im.uploads));return MS::kSuccess;}
        if(a.length()==1&&a.asString(0)=="close"){im.src.close();view->panel="";return MS::kSuccess;}
        if(a.length()!=6|| !im.src.set(a.asString(1).asChar(),a.asInt(2),a.asInt(3),a.asInt(4),a.asInt(5)))return MS::kInvalidParameter;
        view->panel=a.asString(0);return MS::kSuccess;
    }
};
}
MStatus initializePlugin(MObject obj){
    MFnPlugin plug(obj,"DualView","1.0","Any");
    directory=plug.loadPath();
    auto* r=MRenderer::theRenderer();if(!r)return MS::kFailure;
    view=std::make_unique<Override>();
    MStatus status=r->registerOverride(view.get());
    if(!status){view.reset();return status;}
    status=plug.registerCommand(LUV_COMMAND,Feed::create);
    if(!status){r->deregisterOverride(view.get());view.reset();}
    return status;
}
MStatus uninitializePlugin(MObject obj){
    auto* r=MRenderer::theRenderer();
    if(view&&r){
        MStatus status=r->deregisterOverride(view.get());if(!status)return status;
        view->image.release();
    }
    view.reset();MFnPlugin plug(obj);return plug.deregisterCommand(LUV_COMMAND);
}
