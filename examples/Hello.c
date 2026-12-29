/* Minimal FvpPlugin ABI 1 example. No system changes or background tasks. */
#include "fvp_plugin.h"
#include <string.h>

int __cdecl FvpPlugin_Init(const FvpHost *host) {
    if (!host || host->abi_version != FVP_PLUGIN_ABI || host->struct_size < sizeof *host ||
        !host->plugin_id || strcmp(host->plugin_id, "Hello") || !host->game_id ||
        !host->engine_exe || !host->game_root || !host->log) return 1;
    host->log(host->plugin_id, host->game_id);
    return 0;
}
