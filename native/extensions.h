/* FvpPlugin ABI 1. Header and file verification shared with FVP Text Jump.
   See LICENSE-Text-Jump.txt. Studio never scans for executable plugins. */
#ifndef STUDIO_EXTENSIONS
#define STUDIO_EXTENSIONS
#define FVP_BUILD_HOST
#include "fvp_plugin.h"
#include <bcrypt.h>

static INIT_ONCE startup_once=INIT_ONCE_STATIC_INIT;
static FvpHost contracts[16];
static wchar_t plugin_root[MAX_PATH];
static char activation[1700],game_id[40],original_exe[64];
static void __cdecl plugin_note(const char *id,const char *event){
    if(!id||!event)return;
    char msg[168];unsigned k=0;
    while(k<sizeof(msg)-1&&event[k]){msg[k]=event[k]<32||event[k]>126?' ':event[k];k++;}
    msg[k]=0;
    note("Plugin %.32s %s",id,msg);
    if(out)fflush(out);
}
static BOOL trusted_file(HANDLE file, const char *expected) {
    BY_HANDLE_FILE_INFORMATION attrs;
    if (!GetFileInformationByHandle(file, &attrs) || attrs.nNumberOfLinks != 1 ||
        attrs.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT ||
        attrs.nFileSizeHigh || !attrs.nFileSizeLow || attrs.nFileSizeLow > (32u << 20)) return FALSE;
    BCRYPT_ALG_HANDLE alg = NULL;
    BCRYPT_HASH_HANDLE hash = NULL;
    BYTE buf[16384], digest[32];
    DWORD left = attrs.nFileSizeLow, n;
    BOOL ok = !BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) &&
              !BCryptCreateHash(alg, &hash, NULL, 0, NULL, 0, 0);
    while (ok && left) {
        ok = ReadFile(file, buf, sizeof buf, &n, NULL) && n && n <= left &&
             !BCryptHashData(hash, buf, n, 0);
        if (ok) left -= n;
    }
    if (ok) ok = !BCryptFinishHash(hash, digest, sizeof digest, 0);
    if (hash) BCryptDestroyHash(hash);
    if (alg) BCryptCloseAlgorithmProvider(alg, 0);
    if (!ok) return FALSE;
    char hex[65];
    for (unsigned i = 0; i < 32; ++i) snprintf(hex+2*i, 3, "%02x", (unsigned)digest[i]);
    return !strcmp(hex, expected);
}


static void start_extension(FvpHost *api,const char *digest){
    const char *id=api->plugin_id;
    wchar_t file[MAX_PATH];
    int n=swprintf(file,MAX_PATH,L"%ls\\.studio-plugins\\%hs.plugin.dll",plugin_root,id);
    if(n<0||n>=MAX_PATH){plugin_note(id,"E11-path");return;}
    HANDLE fd=CreateFileW(file,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,NULL);
    if(fd==INVALID_HANDLE_VALUE){plugin_note(id,"E12-missing");return;}
    if(!trusted_file(fd,digest)){CloseHandle(fd);plugin_note(id,"E13-digest");return;}
    HMODULE ext=LoadLibraryExW(file,NULL,LOAD_LIBRARY_SEARCH_SYSTEM32);
    CloseHandle(fd);
    if(!ext){plugin_note(id,"E14-library");return;}
    FvpInit init=(FvpInit)GetProcAddress(ext,"FvpPlugin_Init");
    if(!init){FreeLibrary(ext);plugin_note(id,"E15-export");return;}
    int rc=init(api);
    if(rc){char msg[48];snprintf(msg,sizeof msg,"E16-init-%d",rc);plugin_note(id,msg);}
    else plugin_note(id,"ready");
}
static BOOL CALLBACK start_all(PINIT_ONCE once,void *unused,void **context){
    (void)once;(void)unused;(void)context;
    init_config();
    DWORD n=GetModuleFileNameW(NULL,plugin_root,MAX_PATH);
    if(!n||n>=MAX_PATH)return TRUE;
    wchar_t *slash=wcsrchr(plugin_root,L'\\');
    if(!slash||_wcsicmp(slash+1,L"FvpPlay.exe"))return TRUE;
    *slash=0;
    n=GetEnvironmentVariableA("FVP_STUDIO_ABI1",activation,sizeof activation);
    if(!n||n>=sizeof activation){plugin_note("Host","No active session");return TRUE;}
    SetEnvironmentVariableA("FVP_STUDIO_ABI1",NULL);
    char *plan=strchr(activation,'|');
    if(!plan||plan-activation>=sizeof(game_id))goto bad;
    *plan++=0;strcpy(game_id,activation);
    char *line=strchr(plan,'|');
    if(!line||line-plan>=sizeof(original_exe))goto bad;
    *line++=0;strcpy(original_exe,plan);
    int count=0;
    while(*line){
        char *next=strchr(line,';');if(next)*next++=0;
        char *hash=strchr(line,':');if(!hash||count==16)goto bad;
        *hash++=0;
        if(!*line||strlen(line)>32||strspn(line,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")!=strlen(line)||
           strlen(hash)!=64||strspn(hash,"abcdef0123456789")!=64||!_stricmp(line,"Text-Jump"))goto bad;
        for(int i=0;i<count;i++)if(!_stricmp(line,contracts[i].plugin_id))goto bad;
        contracts[count++]=(FvpHost){FVP_PLUGIN_ABI,sizeof(FvpHost),game_id,original_exe,line,plugin_root,plugin_note,NULL};
        if(!next)break;
        line=next;
    }
    for(int i=0;i<count;i++)start_extension(contracts+i,contracts[i].plugin_id+strlen(contracts[i].plugin_id)+1);
    plugin_note("Host","finished");return TRUE;
bad:
    plugin_note("Host","invalid session");return TRUE;
}
void WINAPI FvpStartup(LPSTARTUPINFOA info){
    GetStartupInfoA(info);
    DWORD err=GetLastError();
    InitOnceExecuteOnce(&startup_once,start_all,NULL,NULL);
    SetLastError(err);
}
#endif
