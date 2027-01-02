// Windows host for the reconstructed FVP loop. No global input hooks,
// exclusive modes, display settings changes, sound devices or disk saves.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "player.hpp"
#include "hd_scene.hpp"
#include "presenter.hpp"
#include <chrono>
#include <iostream>
#include <thread>

namespace fvp {
namespace {
using Step = WindowPump::Step;
using U32 = render::U32;
using Steady = std::chrono::steady_clock;

struct Views {
    static constexpr wchar_t name[] = L"FvpOriginalModel";
    HWND top = nullptr, child = nullptr;
    HINSTANCE instance = GetModuleHandleW(nullptr);
    bool registered = false, live = false, tracking = false, overflow = false;
    unsigned routed = 0, changes = 0;
    Size client{}, monitor{}, physical{};
    RECT bounds{}, work{};
    std::array<Step,512> queue{};
    unsigned first = 0, length = 0;
    const Step* posted = nullptr;

    ~Views() {
        live = false;
        if (top) DestroyWindow(top);
        if (registered) UnregisterClassW(name, instance);
    }
    static bool accepts(bool parent, UINT msg, WPARAM w) {
        if (msg == WM_PAINT) return true;
        if (parent)
            return msg == WM_ACTIVATEAPP || msg == WM_CLOSE || msg == WM_COMMAND ||
                   (msg == WM_SYSCOMMAND && (w&0xfff0) == SC_MAXIMIZE) ||
                   (msg == WM_SYSKEYDOWN && w == VK_RETURN) ||
                   ((msg == WM_KEYDOWN || msg == WM_KEYUP) && w < 256) || msg == WM_MOUSEWHEEL;
        return msg == WM_MOUSEMOVE || msg == WM_MOUSELEAVE || msg == WM_LBUTTONDOWN ||
               msg == WM_LBUTTONUP || msg == WM_RBUTTONDOWN || msg == WM_RBUTTONUP;
    }
    static LRESULT CALLBACK procedure(HWND hwnd, UINT id, WPARAM w, LPARAM l) noexcept {
        auto* self = reinterpret_cast<Views*>(GetWindowLongPtrW(hwnd,GWLP_USERDATA));
        if (id == WM_NCCREATE) {
            auto* init = reinterpret_cast<CREATESTRUCTW*>(l);
            self = static_cast<Views*>(init->lpCreateParams);
            SetWindowLongPtrW(hwnd,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(self));
            if (init->style & WS_CHILD) self->child = hwnd;
            else self->top = hwnd;
        }
        if (!self) return DefWindowProcW(hwnd,id,w,l);
        const bool parent = hwnd == self->top;
        const Step* injected = self->posted;
        if (injected && injected->msg == id && (injected->kind == Step::Parent) == parent) {
            self->posted = nullptr;
            ++self->routed;
        } else injected = nullptr;
        if (id == WM_ERASEBKGND) return 1;
        if (id == WM_MOUSEWHEEL && !parent)
            return DefWindowProcW(hwnd,id,w,l); // route to the parent once
        if (!accepts(parent,id,w)) return DefWindowProcW(hwnd,id,w,l);
        if (id == WM_PAINT && !injected) {
            PAINTSTRUCT paint{};
            const HDC dc = BeginPaint(hwnd,&paint);
            if (parent && dc)
                FillRect(dc,&paint.rcPaint,static_cast<HBRUSH>(GetStockObject(BLACK_BRUSH)));
            EndPaint(hwnd,&paint);
        }
        if (!self->live && !injected) return 0;
        Step s;
        s.kind = parent ? Step::Parent : Step::Child;
        s.msg = id;
        s.w = U32(w);
        s.l = U32(l);
        if (id == WM_SYSKEYDOWN) {
            if (!(s.l & (1u<<29)) || (s.l & (1u<<30))) return 0;
            s.alt = true;
        }
        if (id == WM_SYSCOMMAND) s.w = SC_MAXIMIZE;
        if (injected) {
            s.yes = injected->yes;
            s.iconic = injected->iconic;
        } else if (id == WM_LBUTTONDOWN || id == WM_RBUTTONDOWN) {
            SetCapture(hwnd);
        } else if ((id == WM_LBUTTONUP || id == WM_RBUTTONUP) &&
                   !(w & (MK_LBUTTON | MK_RBUTTON)) && GetCapture() == hwnd) {
            ReleaseCapture();
        }
        if (!injected && id == WM_MOUSEMOVE) {
            if (self->tracking) return 0;
            TRACKMOUSEEVENT track{sizeof(track),TME_LEAVE,hwnd,0};
            self->tracking = TrackMouseEvent(&track) != FALSE;
        }
        if (id == WM_MOUSELEAVE) self->tracking = false;
        // D3D9 can re-enter window code during Reset and Present. Only queue
        // events here. No VM step may run inside another VM step.
        if (self->length == self->queue.size()) self->overflow = true;
        else self->queue[(self->first + self->length++) % self->queue.size()] = s;
        return 0;
    }
    bool next(Step& s) {
        check(!overflow, "player message queue limit");
        if (!length) return false;
        s = queue[first];
        first = (first+1) % queue.size();
        --length;
        return true;
    }
    Step route(const Step& s) {
        if (s.kind == Step::Quit || s.kind == Step::Idle) return s;
        const bool parent = s.kind == Step::Parent;
        check(accepts(parent,s.msg,s.w), "unsupported replay message");
        const HWND target = parent ? top : child;
        check(PostMessageW(target,s.msg,s.w,LPARAM(s.l)), "post to player");
        MSG message{};
        check(PeekMessageW(&message,target,s.msg,s.msg,PM_REMOVE) && message.hwnd == target &&
              message.message == s.msg && U32(message.wParam) == s.w && U32(message.lParam) == s.l,
              "retrieve player message");
        posted = &s;
        DispatchMessageW(&message);
        Step received;
        check(!posted && next(received) && !length && received.kind == s.kind &&
              received.msg == s.msg && received.alt == s.alt, "unexpected player message");
        return received;
    }
    void open(const PlayerOptions& option) {
        WNDCLASSW cls{};
        cls.lpfnWndProc = procedure;
        cls.hInstance = instance;
        cls.hCursor = LoadCursorW(nullptr,MAKEINTRESOURCEW(32512));
        cls.lpszClassName = name;
        registered = RegisterClassW(&cls) != 0;
        check(registered,"register player class");
        const DWORD extra = option.hidden() ? WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW : 0;
        check(CreateWindowExW(extra,name,L"FVP Studio  |  Alt + Enter",WS_POPUP | WS_CLIPCHILDREN,
                              0,0,1,1,nullptr,nullptr,instance,this) != nullptr,"create parent");
        check(CreateWindowExW(0,name,L"",WS_CHILD | WS_VISIBLE,0,0,1,1,top,nullptr,instance,this)
              != nullptr,"create drawing window");
        MONITORINFO info{};
        info.cbSize = sizeof(info);
        check(GetMonitorInfoW(MonitorFromWindow(top,MONITOR_DEFAULTTOPRIMARY),&info),
              "query primary display");
        bounds = info.rcMonitor;
        work = info.rcWork;
        physical = {int(bounds.right-bounds.left),int(bounds.bottom-bounds.top)};
        monitor = option.scripted() ? option.replay : physical;
        arrange(option,0,option.canvas);
    }
    void arrange(const PlayerOptions& option, int mode, Size output) {
        const DWORD style = WS_CLIPCHILDREN | ((mode || option.hidden()) ? WS_POPUP :
                            (WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX));
        const DWORD visible = IsWindowVisible(top) ? WS_VISIBLE : 0;
        SetWindowLongPtrW(top,GWL_STYLE,LONG_PTR(style|visible));
        int x = bounds.left, y = bounds.top;
        Size parent = monitor;
        client = output;
        if (!mode) {
            RECT rect{};
            check(AdjustWindowRect(&rect,style,FALSE),"window frame size");
            const Size extra{int(rect.right-rect.left),int(rect.bottom-rect.top)};
            const Size available{int(work.right-work.left)-extra.width,
                                 int(work.bottom-work.top)-extra.height};
            if (!option.scripted() && (client.width > available.width || client.height > available.height))
                client = render::fit(output,available);
            parent = {client.width+extra.width,client.height+extra.height};
            x = work.left+(work.right-work.left-parent.width)/2;
            y = work.top+(work.bottom-work.top-parent.height)/2;
        }
        check(client.width > 0 && client.height > 0,"invalid player size");
        constexpr UINT flags = SWP_NOZORDER | SWP_NOACTIVATE;
        check(SetWindowPos(top,nullptr,x,y,parent.width,parent.height,flags | SWP_FRAMECHANGED),
              "arrange player");
        RECT actual{};
        check(GetClientRect(top,&actual), "parent extent");
        check(SetWindowPos(child,nullptr,(actual.right-client.width)/2,(actual.bottom-client.height)/2,
                           client.width,client.height,flags),"arrange drawing window");
        check(GetClientRect(child,&actual) && actual.right == client.width &&
              actual.bottom == client.height, "drawing extent");
        if (option.hidden()) check(!IsWindowVisible(top),"hidden player became visible");
        else InvalidateRect(top,nullptr,FALSE);
        ++changes;
    }
    render::Point project(int x, int y, Size output) const {
        return {int(std::int64_t(x)*output.width/client.width),
                int(std::int64_t(y)*output.height/client.height)};
    }
};

class WinPlayer final : public Player, public WindowPump::Bridge {
    PlayerOptions option;
    Views windows;
    std::unique_ptr<render::Presenter> gpu;
    std::unique_ptr<WindowPump> loop;
    Steady::time_point start{}, moviePoll{};
    unsigned sweeps = 0, paints = 0, resets = 0, submitted = 0;
    bool running = false;
    Size lastBack{}, lastScene{};

    bool doubled() const override { return option.hd; }
    bool uhdPreview() const override { return option.uhdPreview; }
    int time(Clock which, int fallback) override {
        if (which == Start) ++sweeps;
        if (option.scripted()) return fallback;
        auto now = Steady::now();
        if (which == Start) start = now;
        const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now-start);
        return int(std::min<std::int64_t>(300000,ms.count()));
    }
    void submit(const render::Plan& original, Host& host, Phase phase) override {
        if (gpu->done()) return;
        render::Plan adapted;
        const render::Plan* plan = &original;
        if (option.hd) {
            adapted = phase == Draw ? render::doubleScene(original,true)
                                    : render::doubleResources(original);
            plan = &adapted;
        } else if (original.mode == 2) {
            // Preserve the script's matched-mode query without asking
            // Windows to take exclusive ownership of the physical display.
            adapted = original;
            adapted.mode = 1;
            plan = &adapted;
        }
        gpu->submit(*plan,host,sweeps,option.hd);
        if (phase == Draw) {
            lastScene = plan->views[0];
            lastBack = plan->output;
            ++submitted;
            if (!running) ++paints;
            // Keep the wait inside the clock interval. An extra WM_PAINT is
            // untimed and must not advance the VM or sleep for a frame.
            if (running && !option.scripted())
                std::this_thread::sleep_until(start+std::chrono::microseconds(16667));
        }
    }
    void reset(const render::DeviceCycle& cycle, Host& host) override {
        if (gpu->done()) return;
        windows.arrange(option,cycle.window.mode,cycle.window.output);
        render::Plan p = cycle.window;
        p.views[0] = p.views[1] = cycle.screen.canvas;
        p.scene = cycle.targets[0];
        p.history = cycle.targets[1];
        p.auxiliary = cycle.targets[2];
        const auto w = p.output;
        p.calls.push_back({render::Op::Reset,{U32(w.width),U32(w.height),0,1},{}});
        const auto backing = render::backing(cycle.screen.canvas,false);
        for (auto id : cycle.targets)
            p.calls.push_back({render::Op::Alloc,{id,U32(backing.width),U32(backing.height),1,0},{}});
        submit(p,host,Initial);
        ++resets;
    }
    void step(const Step& s) {
        const auto& movie = loop->vm.host.movie;
        const auto starts=movie.starts, seeks=movie.seeks;
        if (!option.scripted() && movie.timed()) {
            const auto now = Steady::now();
            if (moviePoll!=Steady::time_point{})
                loop->vm.host.movie.elapse(std::chrono::duration_cast<std::chrono::nanoseconds>(now-moviePoll).count()/100);
            moviePoll = now;
        }
        running = s.kind == Step::Idle;
        loop->remaining = 100000; // per sweep, including scripts with long interactive loops
        loop->step(s);
        if (!option.scripted() && movie.timed() &&
            (movie.starts!=starts || movie.seeks!=seeks)) moviePoll=Steady::now();
        running = false;
    }
    void message(Step& s) {
        const bool closing = s.kind == Step::Parent && s.msg == WM_CLOSE;
        if (closing) {
            s.iconic = IsIconic(windows.top) != FALSE;
            if (s.iconic) ShowWindow(windows.top,SW_RESTORE);
            if (host().exitPrompt)
                s.yes = MessageBoxW(windows.top,L"Exit this scene?",L"FVP Studio",
                                    MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2) == IDYES;
        }
        if (s.kind == Step::Child && (s.msg == WM_LBUTTONDOWN || s.msg == WM_LBUTTONUP ||
                                      s.msg == WM_RBUTTONDOWN || s.msg == WM_RBUTTONUP)) {
            auto p = windows.project(int(s.l&65535),int(s.l>>16),loop->device.window.output);
            s.l = (U32(p.x)&65535) | (U32(p.y)<<16);
        }
        if (s.kind == Step::Child && s.msg == WM_PAINT && gpu->cooperative()) return;
        step(s);
        if (closing && s.yes) loop->end = 1;
        if (s.kind == Step::Parent && s.msg == WM_COMMAND && (s.w&65535)==0x9c42)
            PostMessageW(windows.top,WM_CLOSE,0,0);
    }
    void idle() {
        Step s;
        s.test = gpu->cooperative();
        check(!s.test || s.test == render::DeviceCycle::lost ||
              s.test == render::DeviceCycle::needsReset, "unexpected D3D9 device status");
        s.iconic = IsIconic(windows.top) != FALSE;
        if (!option.hidden() && loop->active) {
            POINT cursor{};
            if (GetCursorPos(&cursor) && ScreenToClient(windows.child,&cursor)) {
                auto p = windows.project(cursor.x,cursor.y,loop->device.window.output);
                s.x = p.x;
                s.y = p.y;
            }
        }
        step(s);
        if (!loop->device.run) {
            check(!option.hidden(), "device unavailable during hidden run");
            MsgWaitForMultipleObjectsEx(0,nullptr,10,QS_ALLINPUT,MWMO_INPUTAVAILABLE);
        }
    }
    void trace() const {
        const auto& h = loop->vm.host;
        std::cout << "{\"backend\":\"window\",\"run\":" << int(loop->device.run)
                  << ",\"delta\":" << loop->delta << ",\"mode\":" << loop->device.window.mode
                  << ",\"request\":" << loop->device.screen.request
                  << ",\"raw\":" << h.input.raw << ",\"down\":" << h.input.down
                  << ",\"wheel\":" << h.input.wheel << ",\"cursor\":[" << h.input.x << ',' << h.input.y
                  << "],\"slot\":[" << h.saves.writes << ',' << h.saves.loads << ','
                  << int(h.saves.resume) << ',' << int(loop->skipClock)
                  << "],\"presented\":" << gpu->frames() << ",\"resets\":" << resets
                  << ",\"client\":[" << windows.client.width << ',' << windows.client.height
                  << "],\"variables\":[";
        for (unsigned i=0; i<8 && i<loop->vm.code.globals; ++i) {
            const auto v = loop->vm.globals[i];
            std::cout << (i ? ",[" : "[") << unsigned(v.tag) << ',' << (v.is(Tag::Int) ? v.bits : 0u) << ']';
        }
        std::cout << "]}\n";
    }

public:
    WinPlayer(const Program& code, PlayerOptions flags) : option(flags) {
        SetProcessDPIAware();
        windows.open(option);
        gpu = render::makeHostedD3d9(windows.child,option.capture,option.hidden() && !option.binarySettings);
        loop = std::make_unique<WindowPump>(code,option.canvas,windows.monitor,false,this);
        host().typeset.hd = option.hd;
    }
    void begin(const WindowPump::Startup& startup) override {
        loop->begin(startup,option.fit);
    }
    const slot::Bytes& finish(bool lastSave) override {
        return loop->finish(lastSave);
    }
    Host& host() override { return loop->vm.host; }
    bool replay(const Step& s) override {
        check(option.scripted(),"missing replay dimensions");
        check(!s.reset && !s.present && (!s.test || s.test == render::DeviceCycle::lost ||
              s.test == render::DeviceCycle::needsReset), "replay requires a working HAL");
        step(windows.route(s));
        if (!option.capture && !option.binarySettings) trace();
        return !gpu->done();
    }
    void run() override {
        check(!option.scripted(),"interactive mode expected");
        if (!option.hidden()) {
            windows.live = true;
            ShowWindow(windows.top,SW_SHOWNORMAL);
            UpdateWindow(windows.top);
        }
        while (!loop->end && (!option.limit || sweeps < option.limit) && !gpu->done()) {
            Step event;
            if (windows.next(event)) {
                message(event);
                continue;
            }
            MSG msg{};
            if (PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) {
                if (msg.message == WM_QUIT) {
                    event.kind = Step::Quit;
                    step(event);
                } else {
                    TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
                continue;
            }
            idle();
            if (option.hidden() && std::none_of(loop->vm.threads.begin(),loop->vm.threads.end(),
                [](const Thread& t) { return t.state != 0; })) break;
        }
        windows.live = false;
    }
    const std::vector<Byte>& picture() const override { return gpu->picture(); }
    void report() const override {
        auto size = [](Size v) { std::cout << '[' << v.width << ',' << v.height << ']'; };
        check(submitted == gpu->frames(),"incomplete presentation");
        if (option.hidden()) check(!IsWindowVisible(windows.top),"unexpected visible player");
        std::cout << "{\"backend\":\"win32\",\"hidden\":" << int(option.hidden())
                  << ",\"replay\":" << int(option.scripted()) << ",\"canvas\":";
        size(option.canvas);
        std::cout << ",\"display\":";
        size(windows.physical);
        std::cout << ",\"client\":";
        size(windows.client);
        std::cout << ",\"last_scene\":";
        size(lastScene);
        std::cout << ",\"last_back\":";
        size(lastBack);
        const auto& movie = loop->vm.host.movie;
        if (!movie.files.empty()) std::cout << ",\"video_cache\":" << movie.peakStreamBytes;
        if (movie.timed())
            std::cout << ",\"video\":{\"received\":" << movie.arrivals
                      << ",\"overwritten\":" << movie.replacements << ",\"complete\":" << movie.completed
                      << ",\"seeks\":" << movie.seeks << '}';
        std::cout << ",\"routed\":" << windows.routed << ",\"frames\":" << gpu->frames()
                  << ",\"sweeps\":" << sweeps << ",\"paints\":" << paints << ",\"resets\":" << resets
                  << ",\"delta\":" << loop->delta << ",\"end\":" << loop->end << "}\n";
    }
};
} // namespace

std::unique_ptr<Player> makePlayer(const Program& code, PlayerOptions options) {
    return std::make_unique<WinPlayer>(code,options);
}
} // namespace fvp
