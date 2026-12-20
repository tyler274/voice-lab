#include <audiocpp.h>
#include <sndfile.h>
#include <iostream>
#include <chrono>
#include <vector>
#include <stdexcept>
using namespace std;
using namespace chrono;
void check(audiocpp_status status) {
    if(status!=AUDIOCPP_OK) throw runtime_error(audiocpp_last_error());
}
int main(int argc,char**argv) try {
    if(argc!=3) return 2;
    SF_INFO info{};
    auto f=sf_open(argv[1],SFM_READ,&info);
    if(!f || info.channels!=1) throw runtime_error("Need a mono reference");
    vector<float> ref(info.frames);
    if(sf_readf_float(f,ref.data(),info.frames)!=info.frames) throw runtime_error("Short reference");
    sf_close(f);
    audiocpp_registry *reg=nullptr;
    check(audiocpp_registry_create(nullptr,&reg));
    audiocpp_model_config config{"meanvc2",nullptr,nullptr,nullptr};
    audiocpp_model *model=nullptr;
    check(audiocpp_model_load(reg,argv[2],&config,nullptr,&model));
    audiocpp_backend_config backend{"cuda",0,4};
    audiocpp_session *session=nullptr;
    check(audiocpp_session_create(model,"vc","streaming",&backend,nullptr,&session));
    auto req=audiocpp_request_create();
    check(audiocpp_request_set_voice_audio(req,ref.data(),ref.size(),info.samplerate,1));
    check(audiocpp_stream_start(session,req));
    const char *device,*name,*description;int idx;
    check(audiocpp_session_backend(session,&device,&idx,&name,&description));
    cerr<<device<<" "<<name<<" "<<description<<endl;
    size_t sent=0;int64_t offset=0;
    auto emit=[&](const audiocpp_result*result,size_t skip){
        const float *data;size_t frames;int rate,ch;
        auto status=audiocpp_result_audio(result,&data,&frames,&rate,&ch);
        if(status==AUDIOCPP_ERR_NOT_AVAILABLE && !skip) return;
        check(status);
        if(ch!=1 || frames<skip) throw runtime_error("Unexpected audio layout");
        if(!sent) cerr<<"rate "<<rate<<endl;
        cout.write(reinterpret_cast<const char*>(data+skip),(frames-skip)*sizeof(float)).flush();
        sent+=frames-skip;
    };
    vector<float> buf(2560);
    cerr<<"ready"<<endl;
    while(cin.read(reinterpret_cast<char*>(buf.data()),buf.size()*sizeof(float)) || cin.gcount()) {
        size_t frames=cin.gcount()/sizeof(float);
        auto start=steady_clock::now();
        audiocpp_event *event=nullptr;
        check(audiocpp_stream_push(session,buf.data(),frames,16000,1,offset,&event));
        offset+=frames;
        if(event){emit(audiocpp_event_as_result(event),0);audiocpp_event_free(event);}
        cerr<<"chunk "<<offset<<" "<<sent<<" "<<duration<double,milli>(steady_clock::now()-start).count()<<endl;
    }
    audiocpp_result *result=nullptr;
    check(audiocpp_stream_finish(session,&result));
    emit(result,sent);
    audiocpp_result_free(result);audiocpp_request_free(req);audiocpp_session_free(session);
    audiocpp_model_free(model);audiocpp_registry_free(reg);
    return sent?0:1;
} catch(const exception& e){cerr<<e.what()<<endl;return 1;}
