#!/usr/bin/env python3
"""Exercise the production frame power cycle and sleep cleanup with recording panel stubs."""
from pathlib import Path
import subprocess
import tempfile
s=(Path(__file__).resolve().parents[2]/"src/driver/EpdiyDriver.cpp").read_text()
# Power state (rails, lock), the frame path and deepSleep(), as compiled on the device.
p=s.index("\n",s.index("RefreshMode g_baseMode"))
q=s.index("// One 1-bpp byte",p)
a=s.index("enum class Draw")
b=s.index("}  // namespace",a)
c=s.index("void EpdiyDriver::deepSleep(")
d=s.index("void EpdiyDriver::display(",c)
code=r"""
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string>
using EpdWaveform=int;
struct EpdiyHighlevelState {uint8_t* front_fb; uint8_t* back_fb;};
static uint8_t frontFb[4],backFb[4];
static EpdiyHighlevelState g_hl{frontFb,backFb};
static int MY_WAVEFORM,fastWave;
static bool g_started=true,g_glassMatchesFront=true,g_resyncPending,g_deepInk,g_builtinInk,powerGood=true;
static std::string calls;
static const EpdWaveform* selected;
enum EpdDrawError {EPD_DRAW_SUCCESS=0, EPD_DRAW_EMPTY_LINE_QUEUE=1, FAILED=2};
static EpdDrawError clearError=EPD_DRAW_SUCCESS,drawError=EPD_DRAW_SUCCESS;
#define LOG_INF(tag, ...) ((void)std::printf(__VA_ARGS__))
#define LOG_ERR(...) ((void)0)
static constexpr int MODE_GC16=0;
// FreeRTOS mutex: never taken twice, always given back.
using SemaphoreHandle_t=int*;
static constexpr int pdTRUE=1;
static constexpr unsigned portMAX_DELAY=~0u;
static int lockDepth;
static int xSemaphoreTake(SemaphoreHandle_t,unsigned){assert(lockDepth==0);++lockDepth;return pdTRUE;}
static int xSemaphoreGive(SemaphoreHandle_t){assert(lockDepth==1);--lockDepth;return pdTRUE;}
// A power-hold timer (if one comes back) never fires here, so held rails stay up.
using esp_timer_handle_t=int*;
[[maybe_unused]] static void esp_timer_stop(esp_timer_handle_t){}
[[maybe_unused]] static void esp_timer_start_once(esp_timer_handle_t,uint64_t){}
static int64_t esp_timer_get_time(){return 0;}
static void epd_poweron(){calls+='+';}
static void epd_poweroff(){calls+='-';}
namespace metalioplus {bool panelPowerGood(){return powerGood;}}
static int epd_ambient_temperature(){return 25;}
static int epd_width(){return 4;}
static int epd_height(){return 2;}
static const EpdWaveform* my_waveform_fast(){return &fastWave;}
static void epd_hl_waveform(EpdiyHighlevelState*,const EpdWaveform* wave){selected=wave;}
static EpdDrawError epd_hl_update_screen_full(EpdiyHighlevelState*,int,int){calls+='D';return drawError;}
static EpdDrawError epd_hl_update_screen(EpdiyHighlevelState*,int,int){calls+='D';return drawError;}
static EpdDrawError epd_hl_update_screen_from_white(EpdiyHighlevelState*,int,int){calls+='R';return drawError;}
static EpdDrawError epd_clear_once_checked(){calls+='C';return clearError;}
static int epd_last_leading_skip(){return 0;}
static int epd_last_trailing_skip(){return 0;}
struct EpdBus {};
struct EpdiyDriver {void deepSleep(EpdBus&);};
"""+s[p:q]+s[a:b]+s[c:d]+r"""
// One frame of each kind: the rails come up once and drop once, with the lock released.
static void frame(Draw how,const char* expected){
 calls.clear();drawFront(how);
 if(calls!=expected){std::fprintf(stderr,"draw %d: got %s, expected %s\n",static_cast<int>(how),calls.c_str(),expected);assert(false);}
 assert(lockDepth==0);
}
int main(){
 EpdBus bus; EpdiyDriver driver;
 frame(Draw::Gc16Reinforced,"+D-");assert(selected==&fastWave && g_builtinInk && !g_deepInk);
 frame(Draw::Gc16All,"+D-");assert(selected==&MY_WAVEFORM && g_deepInk);
 frame(Draw::Tuned,"+D-");
 frame(Draw::TunedClean,"+CR-");
 frame(Draw::TunedCleanFromFront,"+CD-");
 // Frames in quick succession each power up and down: no rails held between them.
 calls.clear();drawFront(Draw::Gc16Reinforced);drawFront(Draw::Gc16Reinforced);assert(calls=="+D-+D-");
 // A line-stream fault redraws inside the same power cycle, then asks for a resync.
 drawError=EPD_DRAW_EMPTY_LINE_QUEUE;g_resyncPending=false;
 frame(Draw::Gc16Reinforced,"+DD-");assert(g_resyncPending && !g_glassMatchesFront);
 drawError=EPD_DRAW_SUCCESS;g_resyncPending=false;
 // Panel power failure: nothing drawn, rails dropped.
 powerGood=false;frame(Draw::Gc16All,"+-");assert(!g_glassMatchesFront);powerGood=true;
 // deepSleep(): redraw the sleep image on every pixel unless it already is, then drop the rails again.
 calls.clear();g_deepInk=false;g_glassMatchesFront=true;driver.deepSleep(bus);
 assert(calls=="+D--" && g_glassMatchesFront && g_deepInk && selected==&MY_WAVEFORM && lockDepth==0);
 calls.clear();g_deepInk=false;g_started=false;driver.deepSleep(bus);assert(calls.empty());
 calls.clear();g_started=true;g_glassMatchesFront=false;driver.deepSleep(bus);assert(calls=="-");
 calls.clear();g_glassMatchesFront=true;powerGood=false;driver.deepSleep(bus);
 assert(calls=="+--" && !g_glassMatchesFront);
 calls.clear();powerGood=true;g_glassMatchesFront=true;drawError=FAILED;driver.deepSleep(bus);
 assert(calls=="+D--" && !g_glassMatchesFront);
 calls.clear();g_deepInk=true;g_glassMatchesFront=true;drawError=EPD_DRAW_SUCCESS;driver.deepSleep(bus);
 assert(calls=="-" && lockDepth==0);
 puts("Every frame powers the rails up and drops them after; sleep redraws every pixel once, failures handled");
}
"""
with tempfile.TemporaryDirectory(prefix="epdiy-sleep-") as tmp:
 p=Path(tmp);(p/"test.cpp").write_text(code)
 subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-Werror","-fsanitize=address,undefined",str(p/"test.cpp"),"-o",str(p/"test")],check=True)
 subprocess.run([str(p/"test")],check=True)
