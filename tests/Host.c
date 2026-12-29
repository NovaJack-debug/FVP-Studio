/* An x86 console fixture. It deliberately has no engine, D3D or GUI. */
#include <windows.h>
#include <stdio.h>
#include <wchar.h>
#include <string.h>
#include <stdarg.h>
static FILE *out;
static void note(const char *format,...){
    va_list args;va_start(args,format);
    vfprintf(stdout,format,args);va_end(args);
    fputc('\n',stdout);
}
static void init_config(void){out=stdout;}
#include "../native/extensions.h"
int main(void){
    STARTUPINFOA test={0};
    FvpStartup(&test);
    FvpStartup(&test);
    if(test.cb!=sizeof(test))return 1;
    if(GetEnvironmentVariableA("FVP_STUDIO_ABI1",NULL,0))return 2;
    return 0;
}
