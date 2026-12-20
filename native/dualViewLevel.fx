float4x4 matrixVP : WorldViewProjection;
Texture2D levelImage;
SamplerState bilinear { Filter=MIN_MAG_MIP_LINEAR; AddressU=Clamp; AddressV=Clamp; };
struct VSOut {float4 p:SV_POSITION;float2 t:TEXCOORD0;};
VSOut quad(float3 p:POSITION,float2 t:TEXCOORD0){VSOut o;o.p=mul(float4(p,1.0),matrixVP);o.t=t;return o;}
float4 renderLevel(VSOut i):SV_Target{return float4(levelImage.Sample(bilinear,i.t).rgb,1);}
technique10 Main {
    pass background {
        SetVertexShader(CompileShader(vs_5_0,quad()));
        SetGeometryShader(NULL);
        SetPixelShader(CompileShader(ps_5_0,renderLevel()));
    }
}
