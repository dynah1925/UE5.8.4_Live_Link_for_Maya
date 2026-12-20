#pragma once
#include <d3d11.h>
#include <dxgi.h>
#include <wrl/client.h>
#include <cstdint>

// The existing CPU feed is the first-frame and device mismatch fallback.
// Work only on the render thread, in the VP2 setup pass. Never pass a
// foreign GPU texture to Maya's allocator or block on a process mutex.
class Vp2Shared {
    template<typename T> using Ptr=Microsoft::WRL::ComPtr<T>;
    Ptr<IDXGIKeyedMutex> key;
    Ptr<ID3D11Texture2D> source;
    std::uint64_t shared=0;
    unsigned consecutive=0;
    static volatile LONG* words(const unsigned char* p) {
        return reinterpret_cast<volatile LONG*>(const_cast<unsigned char*>(p));
    }
public:
    void reset(const unsigned char* p) {
        if(p && words(p)[13]>0) InterlockedExchange(words(p)+13,0);
        key.Reset();source.Reset();shared=0;consecutive=0;
    }
    void start(const unsigned char* p) {
        if(!p)return;
        InterlockedCompareExchange(words(p)+13,0x47505532,0);
    }
    void disable(const unsigned char* p,LONG code) {
        reset(p);
        InterlockedExchange(words(p)+13,-code);
    }
    void poll(const unsigned char* p,MHWRender::MTexture* dst,unsigned width,unsigned height,
              int x,int y,unsigned& last,unsigned& uploads) {
        volatile LONG* a=words(p);
        auto seq=unsigned(a[16]);
        if (!seq || seq==last || seq&1 || a[13]!=0x47505532)return;
        MemoryBarrier();
        if (a[26]!=-2 || a[19]!=1 || a[31]!=a[2] || a[3]!=x || a[4]!=y ||
            unsigned(a[29])!=width || unsigned(a[30])!=height) return;
        auto handle=std::uint64_t(unsigned(a[27]))|(std::uint64_t(unsigned(a[28]))<<32);
        MemoryBarrier();
        if (!handle || unsigned(a[16])!=seq) return;
        // For DX11 MTexture::resourceHandle returns a shader resource view.
        auto* view=static_cast<ID3D11ShaderResourceView*>(dst->resourceHandle());
        if(!view){disable(p,1);return;}
        Ptr<ID3D11Resource> output;
        view->GetResource(&output);
        Ptr<ID3D11Texture2D> target;
        if(!output || FAILED(output.As(&target))){disable(p,2);return;}
        D3D11_TEXTURE2D_DESC desc{};
        target->GetDesc(&desc);
        if (desc.Width!=width || desc.Height!=height || desc.SampleDesc.Count!=1 ||
           desc.Usage!=D3D11_USAGE_DEFAULT || (desc.Format!=DXGI_FORMAT_B8G8R8A8_UNORM &&
           desc.Format!=DXGI_FORMAT_B8G8R8A8_TYPELESS && desc.Format!=DXGI_FORMAT_B8G8R8A8_UNORM_SRGB)) {
            disable(p,3);return;
        }
        Ptr<ID3D11Device> device;
        target->GetDevice(&device);
        if (!device){disable(p,4);return;}
        if (handle!=shared) {
            key.Reset();source.Reset();shared=0;
            if(FAILED(device->OpenSharedResource(reinterpret_cast<HANDLE>(handle),
                IID_PPV_ARGS(source.GetAddressOf()))) || !source || FAILED(source.As(&key))) {
                disable(p,5);return;
            }
            D3D11_TEXTURE2D_DESC src{}; source->GetDesc(&src);
            if (src.Width!=width || src.Height!=height ||
                src.Format!=DXGI_FORMAT_B8G8R8A8_UNORM || src.SampleDesc.Count!=1) {
                disable(p,6);return;
            }
            shared=handle;
        }
        Ptr<ID3D11DeviceContext> context;
        device->GetImmediateContext(&context);
        if(!context || !key){disable(p,7);return;}
        HRESULT got=key->AcquireSync(0,0);
        if(got==WAIT_TIMEOUT || got==DXGI_ERROR_WAIT_TIMEOUT){
            InterlockedIncrement(a+15);
            if(++consecutive>=8)disable(p,8);
            return;
        }
        if(got!=S_OK){disable(p,9);return;}
        bool fresh=unsigned(a[16])==seq && a[31]==a[2] && a[26]==-2;
        if(fresh) {
            context->CopySubresourceRegion(target.Get(),0,0,0,0,source.Get(),0,nullptr);
            context->Flush();
        }
        if(key->ReleaseSync(0)!=S_OK){disable(p,10);return;}
        if(fresh) {
            consecutive=0;
            last=seq;
            ++uploads;
            InterlockedIncrement(a+14);
        }
    }
};
