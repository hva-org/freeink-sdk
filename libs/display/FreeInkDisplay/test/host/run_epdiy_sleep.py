#!/usr/bin/env python3
"""Exercise the production frame power cycle, sleep cleanup and draw waveform selection with recording stubs."""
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
// The sliced namespace block references the epdiy geometry rect.
struct EpdRect { int x; int y; int width; int height; };
enum class RefreshMode {Full,Half,Fast};
struct EpdiyHighlevelState {uint8_t* front_fb; uint8_t* back_fb;};
static uint8_t frontFb[4],backFb[4];
static EpdiyHighlevelState g_hl{frontFb,backFb};
static int MY_WAVEFORM,fastWave,shortDWave;
static int lastMode;
static bool g_started=true,g_glassMatchesFront=true,g_resyncPending,g_deepInk,g_builtinInk,powerGood=true;
static bool g_firstFrameAllPixels,g_grayApprox,g_tuned;
constexpr uint32_t kLargeChangeDivisor = 4;
static std::string calls;
static const EpdWaveform* selected;
enum EpdDrawError {EPD_DRAW_SUCCESS=0, EPD_DRAW_EMPTY_LINE_QUEUE=1, FAILED=2};
static EpdDrawError clearError=EPD_DRAW_SUCCESS,drawError=EPD_DRAW_SUCCESS;
#define LOG_INF(tag, ...) ((void)std::printf(__VA_ARGS__))
#define LOG_ERR(...) ((void)0)
static constexpr int MODE_GC16=0,MODE_DU=1;
// FreeRTOS: the power lock is never taken twice and always given back. No
// pass is ever in flight here, so waitPass() never takes the pass semaphore.
using SemaphoreHandle_t=int*; using BaseType_t=int;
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
static const EpdWaveform* my_waveform_short_du(){return &shortDWave;}
static void epd_hl_waveform(EpdiyHighlevelState*,const EpdWaveform* wave){selected=wave;}
static EpdDrawError epd_hl_update_screen_full(EpdiyHighlevelState*,int,int){calls+='D';return drawError;}
static EpdDrawError epd_hl_update_screen(EpdiyHighlevelState*,int mode,int){calls+='D';lastMode=mode;return drawError;}
static EpdDrawError epd_hl_update_screen_from_white(EpdiyHighlevelState*,int,int){calls+='R';return drawError;}
static EpdDrawError epd_hl_update_window(EpdiyHighlevelState*,int mode,int,EpdRect){calls+='W';lastMode=mode;return drawError;}
static EpdDrawError epd_clear_once_checked(){calls+='C';return clearError;}
static int epd_last_leading_skip(){return 0;}
static int epd_last_trailing_skip(){return 0;}
// The pass task never runs on the host.
using TaskHandle_t=void*; using UBaseType_t=unsigned;
#define pdPASS 1
#define pdMS_TO_TICKS(x) (x)
static SemaphoreHandle_t xSemaphoreCreateBinary(){static int token;return &token;}
static void vSemaphoreDelete(SemaphoreHandle_t){}
static void xTaskNotifyGive(TaskHandle_t){}
static int ulTaskNotifyTake(int,unsigned){return 0;}
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
static int taskCore=-1;static unsigned taskCaps=0;
static BaseType_t xTaskCreatePinnedToCoreWithCaps(void(*)(void*),const char*,int,void*,UBaseType_t,TaskHandle_t*,int core,unsigned caps){taskCore=core;taskCaps=caps;return 1;}
struct EpdBus {};
struct EpdiyDriver {void deepSleep(EpdBus&);};
"""+s[p:q]+s[a:b]+s[c:d]+r"""
// One frame of each kind: the rails come up once and drop once, with the lock released.
static void frame(Draw how,const char* expected,const EpdRect* window=nullptr){
 calls.clear();drawFront(how,false,window);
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
 // Interactive small changes draw with the short DU table, not the 20-phase stock mode.
 frame(Draw::Du,"+D-");assert(selected==&shortDWave && lastMode==MODE_DU && g_glassMatchesFront);
 const EpdRect window{0,0,4,1};
 frame(Draw::Du,"+W-",&window);assert(selected==&shortDWave && lastMode==MODE_DU);
 frame(Draw::Tuned,"+W-",&window);assert(lastMode==MODE_GC16);
 // Frames in quick succession each power up and down: no rails held between them.
 calls.clear();drawFront(Draw::Gc16Reinforced);drawFront(Draw::Du);drawFront(Draw::Du,false,&window);
 assert(calls=="+D-+D-+W-");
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
 // EchoPoint: the pass task runs on core 1, away from the audio tasks, with its stack in PSRAM.
 assert(ensurePassTask() && taskCore==1 && (taskCaps&MALLOC_CAP_SPIRAM));
 puts("Every frame (DU and window passes too) powers the rails up and drops them after; sleep redraws every pixel once, failures handled; the pass task runs on core 1 with a PSRAM stack");
}
"""
with tempfile.TemporaryDirectory(prefix="epdiy-sleep-") as tmp:
 p=Path(tmp);(p/"test.cpp").write_text(code)
 subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-Werror","-fsanitize=address,undefined",str(p/"test.cpp"),"-o",str(p/"test")],check=True)
 subprocess.run([str(p/"test")],check=True)
