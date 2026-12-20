#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <timeapi.h>
#pragma comment(lib,"winmm.lib")
#include <chrono>
#include <d3d11.h>
#include <dxgi1_3.h>
#include <d2d1.h>
#pragma comment(lib,"d2d1.lib")
#include <cmath>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>
#include <algorithm>
#include <cwchar>
#include <string>

// One writer. The reader accepts a copy only when the sequence is even and unchanged.
// The first cache line belongs to Maya, the second to the capture process.
struct Shared {
    volatile LONG stop;
    volatile LONG fps;
    volatile LONG request;
    LONG x,y,w,h,sourceW,sourceH,pad;
    UINT64 host;
    // A short overlap lets VP2 receive a fresh crop before the navigation
    // presenter disappears. Existing clients leave this word zero.
    volatile LONG mirrorCrop;
    // Only the native VP2 consumer opts in. Zero preserves all older clients.
    volatile LONG shareWanted, gpuReads, gpuMisses;
    volatile LONG sequence;
    LONG width, height;
    volatile LONG state;
    volatile LONG submitted, displayed, active, error, received, observed;
    volatile LONG fullRequest; // request id of the last complete CPU image
    LONG sharedLo,sharedHi,sharedW,sharedH,sharedRequest;
};
static_assert(sizeof(Shared)==128);
static_assert(offsetof(Shared,mirrorCrop)==48);
static_assert(offsetof(Shared,shareWanted)==52 && offsetof(Shared,sharedLo)==108);
static_assert(offsetof(Shared,sequence)==64 && offsetof(Shared,host)==40 &&
              offsetof(Shared,fullRequest)==104);
constexpr int capacity = 4096*2304*4;
struct Segment { float x1,y1,x2,y2; UINT32 rgb; };
struct Overlay { volatile LONG version; UINT32 count; Segment lines[32]; };
static_assert(sizeof(Overlay)==648);
using namespace winrt;
using namespace winrt::Windows::Graphics::Capture;
using namespace winrt::Windows::Graphics::DirectX;
using namespace winrt::Windows::Graphics::DirectX::Direct3D11;

bool target(HWND window, DWORD expected) {
    DWORD pid=0;
    if (!IsWindow(window) || !GetWindowThreadProcessId(window,&pid) || pid!=expected) return false;
    HANDLE h=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,pid);
    if (!h) return false;
    wchar_t path[2048]; DWORD n=2048;
    bool ok=QueryFullProcessImageNameW(h,0,path,&n)!=0;
    CloseHandle(h);
    auto name=ok ? wcsrchr(path,L'\\') : nullptr;
    return name && _wcsicmp(name+1,L"UnrealEditor.exe")==0;
}
// A passive child of DualView's dedicated Qt surface. The capture device and
// flip-model swap chain both live in this process. Maya only sends the crop.
struct Presenter {
    HWND child=nullptr,host=nullptr;
    com_ptr<IDXGISwapChain1> chain;
    com_ptr<ID2D1Factory> painter;
    com_ptr<ID2D1RenderTarget> canvas;
    com_ptr<ID2D1SolidColorBrush> brush;
    int width=0,height=0,left=0,top=0,cw=0,ch=0;
    UINT lastCount=0;
    void reset() {
        brush=nullptr; canvas=nullptr;
        chain=nullptr;
        if (child && IsWindow(child)) DestroyWindow(child);
        child=host=nullptr;
        width=height=cw=ch=0;
        lastCount=0;
    }
    ~Presenter() {reset();}
    void draw(Shared* s, ID3D11Texture2D* texture) {
        auto cmd=reinterpret_cast<Overlay*>(reinterpret_cast<BYTE*>(s+1)+capacity);
        LONG id=cmd->version;
        MemoryBarrier();
        UINT n=cmd->count;
        if ((id&1)||!n||n>32) return;
        Segment lines[32];
        memcpy(lines,cmd->lines,n*sizeof(Segment));
        MemoryBarrier();
        if (cmd->version!=id) return;
        if (!canvas) {
            if (!painter) check_hresult(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED,painter.put()));
            com_ptr<IDXGISurface> surface;
            check_hresult(texture->QueryInterface(IID_PPV_ARGS(surface.put())));
            auto props=D2D1::RenderTargetProperties(D2D1_RENDER_TARGET_TYPE_DEFAULT,
                D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM,D2D1_ALPHA_MODE_IGNORE),96.f,96.f);
            check_hresult(painter->CreateDxgiSurfaceRenderTarget(surface.get(),&props,canvas.put()));
            check_hresult(canvas->CreateSolidColorBrush(D2D1::ColorF(0xffffff),brush.put()));
        }
        canvas->BeginDraw();
        float px=(std::max)(1.f,float(width)/cw);
        for (UINT i=0;i<n;++i) {
            auto a=lines[i];
            if (!(fabs(a.x1)<100 && fabs(a.x2)<100 && fabs(a.y1)<100 && fabs(a.y2)<100)) continue;
            auto p=D2D1::Point2F(a.x1*width,a.y1*height),q=D2D1::Point2F(a.x2*width,a.y2*height);
            brush->SetColor(D2D1::ColorF(0x000000,.55f));
            canvas->DrawLine(p,q,brush.get(),px*3.3f);
            brush->SetColor(D2D1::ColorF(a.rgb));
            canvas->DrawLine(p,q,brush.get(),px*(a.rgb==0x69ffb2?1.4f:2.6f));
        }
        check_hresult(canvas->EndDraw());
    }
    void measure(Shared* s) {
        if (!chain) return;
        DXGI_FRAME_STATISTICS stats{};
        if (SUCCEEDED(chain->GetFrameStatistics(&stats)) && stats.PresentCount!=lastCount) {
            lastCount=stats.PresentCount;
            s->displayed=LONG(lastCount);
            InterlockedIncrement(&s->observed);
        }
    }
    bool present(Shared* s, DWORD owner, ID3D11Device* gpu, ID3D11DeviceContext* ctx,
                 ID3D11Texture2D* image,int sw,int sh) {
        LONG n=s->request;
        if (n&1) return false;
        MemoryBarrier();
        HWND dest=reinterpret_cast<HWND>(s->host);
        int x=s->x,y=s->y,w=s->w,h=s->h,srcW=s->sourceW,srcH=s->sourceH;
        MemoryBarrier();
        if (n!=s->request) return false;
        DWORD pid=0;
        if (!dest || srcW!=sw || srcH!=sh || w<=0 || h<=0 || w>sw || h>sh ||
            x<0 || y<0 || x>sw-w || y>sh-h ||
            !GetWindowThreadProcessId(dest,&pid) || pid!=owner ||
            !(GetWindowLongPtrW(dest,GWL_STYLE)&WS_CHILD)) {
            if (child) reset();
            return false;
        }
        if (dest!=host || !IsWindow(child)) {
            reset();
            host=dest;
            SetThreadDpiAwarenessContext(GetWindowDpiAwarenessContext(host));
            child=CreateWindowExW(WS_EX_NOACTIVATE|WS_EX_NOPARENTNOTIFY,L"STATIC",L"",
                WS_CHILD|WS_DISABLED|WS_CLIPSIBLINGS,0,0,1,1,host,nullptr,GetModuleHandleW(nullptr),nullptr);
            if (!child) throw_last_error();
        }
        RECT r{};
        if (!GetClientRect(host,&r) || r.right<=0 || r.bottom<=0) return false;
        double scale=(std::min)(double(r.right)/w,double(r.bottom)/h);
        int a=(std::max)(1,int(scale*w+.5)),b=(std::max)(1,int(scale*h+.5));
        int l=(r.right-a)/2,t=(r.bottom-b)/2;
        if (a!=cw || b!=ch || l!=left || t!=top) {
            if (!SetWindowPos(child,HWND_TOP,l,t,a,b,SWP_NOACTIVATE|SWP_SHOWWINDOW)) throw_last_error();
            left=l;top=t;cw=a;ch=b;
        }
        if (!IsWindowVisible(child)) {s->active=2;return true;}
        if (!chain) {
            auto device=winrt::com_ptr<ID3D11Device>{};
            device.copy_from(gpu);
            auto dx=device.as<IDXGIDevice1>();
            check_hresult(dx->SetMaximumFrameLatency(1));
            com_ptr<IDXGIAdapter> adapter;
            check_hresult(dx->GetAdapter(adapter.put()));
            com_ptr<IDXGIFactory2> factory;
            check_hresult(adapter->GetParent(IID_PPV_ARGS(factory.put())));
            DXGI_SWAP_CHAIN_DESC1 d{};
            d.Width=w;d.Height=h;d.Format=DXGI_FORMAT_B8G8R8A8_UNORM;
            d.SampleDesc.Count=1;d.BufferCount=2;
            d.BufferUsage=DXGI_USAGE_RENDER_TARGET_OUTPUT;
            d.Scaling=DXGI_SCALING_STRETCH;
            d.SwapEffect=DXGI_SWAP_EFFECT_FLIP_DISCARD;
            d.AlphaMode=DXGI_ALPHA_MODE_IGNORE;
            check_hresult(factory->CreateSwapChainForHwnd(gpu,child,&d,nullptr,nullptr,chain.put()));
            width=w;height=h;
        } else if (w!=width || h!=height) {
            brush=nullptr; canvas=nullptr;
            check_hresult(chain->ResizeBuffers(0,w,h,DXGI_FORMAT_UNKNOWN,0));
            width=w;height=h;
        }
        com_ptr<ID3D11Texture2D> back;
        check_hresult(chain->GetBuffer(0,IID_PPV_ARGS(back.put())));
        D3D11_BOX box{UINT(x),UINT(y),0,UINT(x+w),UINT(y+h),1};
        ctx->CopySubresourceRegion(back.get(),0,0,0,0,image,0,&box);
        draw(s,back.get());
        HRESULT hr=chain->Present(1,0);
        check_hresult(hr);
        if (hr==S_OK) InterlockedIncrement(&s->submitted);
        s->active=(hr==S_OK)?1:2;
        measure(s);
        return true;
    }
};
// Single latest GPU frame. Both devices serialize with the same key. A
// skipped acquisition leaves the previous complete image visible and never
// makes either UI wait for the other application.
struct GpuCrop {
    com_ptr<ID3D11Texture2D> tex;
    com_ptr<IDXGIKeyedMutex> lock;
    HANDLE handle=nullptr;
    int width=0,height=0;
    bool disabled=false;
    bool send(Shared* out,ID3D11Device* dev,ID3D11DeviceContext* ctx,ID3D11Texture2D* src,
              int x,int y,int w,int h,int sw,int sh,LONG request) {
        if (disabled || out->shareWanted!=0x47505532) return false;
        D3D11_TEXTURE2D_DESC d{};
        src->GetDesc(&d);
        if (d.Format!=DXGI_FORMAT_B8G8R8A8_UNORM || d.SampleDesc.Count!=1 ||
            d.Width<UINT(x+w) || d.Height<UINT(y+h)) return false;
        if (!tex || width!=w || height!=h) {
            D3D11_TEXTURE2D_DESC t{};
            t.Width=w; t.Height=h; t.Format=d.Format;
            t.SampleDesc.Count=1; t.ArraySize=1; t.MipLevels=1;
            t.BindFlags=D3D11_BIND_SHADER_RESOURCE|D3D11_BIND_RENDER_TARGET;
            t.Usage=D3D11_USAGE_DEFAULT;
            t.MiscFlags=D3D11_RESOURCE_MISC_SHARED_KEYEDMUTEX;
            com_ptr<ID3D11Texture2D> next;
            check_hresult(dev->CreateTexture2D(&t,nullptr,next.put()));
            auto mutex=next.as<IDXGIKeyedMutex>();
            HANDLE nextHandle=nullptr;
            check_hresult(next.as<IDXGIResource>()->GetSharedHandle(&nextHandle));
            tex=std::move(next);lock=std::move(mutex);handle=nextHandle;
            width=w;height=h;
        }
        HRESULT result=lock->AcquireSync(0,0);
        if (result==WAIT_TIMEOUT || result==DXGI_ERROR_WAIT_TIMEOUT) return true;
        if (result!=S_OK) {disabled=true;return false;}
        D3D11_BOX box{UINT(x),UINT(y),0,UINT(x+w),UINT(y+h),1};
        InterlockedIncrement(&out->sequence);
        ctx->CopySubresourceRegion(tex.get(),0,0,0,0,src,0,&box);
        ctx->Flush();
        bool ok=lock->ReleaseSync(0)==S_OK;
        if (ok) {
            UINT64 value=reinterpret_cast<UINT64>(handle);
            out->sharedLo=LONG(value);out->sharedHi=LONG(value>>32);
            out->sharedW=w;out->sharedH=h;out->sharedRequest=request;
            out->width=sw;out->height=sh;out->fullRequest=-2;
        } else disabled=true;
        InterlockedIncrement(&out->sequence);
        return ok;
    }
};
int run(HWND window, DWORD pid, HANDLE parent, DWORD owner, Shared* out) {
    if (!target(window,pid)) return 11;
    init_apartment(apartment_type::multi_threaded);
    if (!GraphicsCaptureSession::IsSupported()) return 12;
    com_ptr<ID3D11Device> gpu;
    com_ptr<ID3D11DeviceContext> ctx;
    check_hresult(D3D11CreateDevice(nullptr,D3D_DRIVER_TYPE_HARDWARE,nullptr,
        D3D11_CREATE_DEVICE_BGRA_SUPPORT,nullptr,0,D3D11_SDK_VERSION,gpu.put(),nullptr,ctx.put()));
    com_ptr<::IInspectable> device;
    check_hresult(CreateDirect3D11DeviceFromDXGIDevice(gpu.as<IDXGIDevice>().get(),device.put()));
    auto direct=device.as<IDirect3DDevice>();
    auto interop=get_activation_factory<GraphicsCaptureItem,IGraphicsCaptureItemInterop>();
    GraphicsCaptureItem item{nullptr};
    check_hresult(interop->CreateForWindow(window,guid_of<GraphicsCaptureItem>(),put_abi(item)));
    auto size=item.Size();
    constexpr auto format=DirectXPixelFormat::B8G8R8A8UIntNormalized;
    auto fits=[](auto s){return s.Width>0 && s.Height>0 && s.Width<=4096 && s.Height<=2304;};
    if (!fits(size)) return 13;
    auto pool=Direct3D11CaptureFramePool::CreateFreeThreaded(direct,format,2,size);
    auto session=pool.CreateCaptureSession(item);
    session.IsCursorCaptureEnabled(false);
    session.StartCapture();
    com_ptr<ID3D11Texture2D> stage;
    using clock=std::chrono::steady_clock;
    auto due=clock::now();
    Presenter presenter;
    GpuCrop crop;
    bool gpuFailed=false;
    while (!out->stop && WaitForSingleObject(parent,0)==WAIT_TIMEOUT) {
        MSG msg;
        while (PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        DWORD current=0;
        if (!GetWindowThreadProcessId(window,&current) || current!=pid) break;
        presenter.measure(out);
        if (IsIconic(window) || !IsWindowVisible(window)) {out->state=2; Sleep(12);continue;}
        auto now=clock::now();
        if (now<due) {
            auto ms=std::chrono::duration_cast<std::chrono::milliseconds>(due-now).count();
            Sleep(static_cast<DWORD>(std::clamp<long long>(ms,1,4)));
            continue;
        }
        auto frame=pool.TryGetNextFrame();
        if (!frame) {Sleep(out->fps>60 ? 1 : 3);continue;}
        if(auto latest=pool.TryGetNextFrame()) frame=std::move(latest);
        auto next=frame.ContentSize();
        if (!fits(next)) {if (next.Width<=0 || next.Height<=0) {Sleep(100);continue;}return 13;}
        if (size.Width!=next.Width || size.Height!=next.Height) {
            frame.Close(); stage=nullptr; size=next;
            pool.Recreate(direct,format,2,size);
            continue;
        }
        com_ptr<ID3D11Texture2D> source;
        auto access=frame.Surface().as<::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
        check_hresult(access->GetInterface(IID_PPV_ARGS(source.put())));
        auto period=std::chrono::microseconds(1000000/std::clamp<int>(out->fps,5,120));
        due=(now-due>=period ? now : due)+period;
        InterlockedIncrement(&out->received);
        out->state=1;
        bool presented=false;
        if (!gpuFailed) {
            try {
                presented=presenter.present(out,owner,gpu.get(),ctx.get(),source.get(),size.Width,size.Height);
                if (presented && !out->mirrorCrop) continue;
            } catch (hresult_error const& e) {
                out->error=e.code().value;
                presenter.reset();
                gpuFailed=true;
            }
        }
        if (!presented) out->active=0;
        if (!stage) {
            D3D11_TEXTURE2D_DESC d{};
            d.Width=size.Width; d.Height=size.Height; d.MipLevels=1; d.ArraySize=1;
            d.Format=DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count=1;
            d.Usage=D3D11_USAGE_STAGING; d.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
            check_hresult(gpu->CreateTexture2D(&d,nullptr,stage.put()));
        }
        // A CPU destination with a crop is the VP2 background, not a
        // request for the whole desktop. Preserve full-image coordinates
        // in the mapping for the existing Maya shader. A zero request
        // rectangle restores full reads for a split/layout measurement.
        const LONG id=out->request;
        MemoryBarrier();
        int x=out->x,y=out->y,w=out->w,h=out->h;
        const bool region=(!out->host || presented) && out->sourceW==size.Width && out->sourceH==size.Height &&
            w>0 && h>0 && w<=size.Width && h<=size.Height &&
            x>=0 && y>=0 && x<=size.Width-w && y<=size.Height-h;
        MemoryBarrier();
        if ((id&1) || id!=out->request) continue;
        if (region && !presented && !out->host) {
            try {
                if (crop.send(out,gpu.get(),ctx.get(),source.get(),x,y,w,h,size.Width,size.Height,id)) continue;
            } catch (hresult_error const&) {
                crop.disabled=true;
            }
        }
        if (region) {
            D3D11_BOX box{UINT(x),UINT(y),0,UINT(x+w),UINT(y+h),1};
            ctx->CopySubresourceRegion(stage.get(),0,0,0,0,source.get(),0,&box);
        } else {
            x=y=0; w=size.Width; h=size.Height;
            ctx->CopyResource(stage.get(),source.get());
        }
        D3D11_MAPPED_SUBRESOURCE m{};
        check_hresult(ctx->Map(stage.get(),0,D3D11_MAP_READ,0,&m));
        InterlockedIncrement(&out->sequence);
        out->width=size.Width;out->height=size.Height;
        const size_t pitch=size.Width*4;
        auto dst=reinterpret_cast<BYTE*>(out+1)+pitch*y+4*x;
        for (int row=0;row<h;++row)
            memcpy(dst+pitch*row,static_cast<const BYTE*>(m.pData)+m.RowPitch*row,size_t(w)*4);
        out->fullRequest=region ? -1 : id;
        InterlockedIncrement(&out->sequence);
        ctx->Unmap(stage.get(),0);
    }
    session.Close(); pool.Close();
    return 0;
}
int wmain(int argc,wchar_t** argv) {
    if (argc!=5) return 10;
    auto window=reinterpret_cast<HWND>(_wcstoui64(argv[1],nullptr,10));
    auto pid=wcstoul(argv[2],nullptr,10);
    DWORD owner=wcstoul(argv[3],nullptr,10);
    HANDLE parent=OpenProcess(SYNCHRONIZE,FALSE,owner);
    auto map=OpenFileMappingW(FILE_MAP_WRITE,FALSE,argv[4]);
    if (!map || !parent) return 14;
    auto out=static_cast<Shared*>(MapViewOfFile(map,FILE_MAP_WRITE,0,0,128+capacity+sizeof(Overlay)));
    if (!out) return 15;
    int rc=0;
    bool precise=timeBeginPeriod(1)==0;
    try {rc=run(window,pid,parent,owner,out);}
    catch (hresult_error const& e) {out->state=e.code().value;rc=16;}
    catch (...) {rc=17;}
    if (precise) timeEndPeriod(1);
    UnmapViewOfFile(out); CloseHandle(map); CloseHandle(parent);
    return rc;
}
