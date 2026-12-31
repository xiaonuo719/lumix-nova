// Nova sender: user-selected JPEGs, one confirmed receiver, no relay.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"image/jpeg"
	"io"
	"nova/sender/ble"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unicode"
)

type receiver struct{ Event, ID, Name string }

func printable(s string) bool {
	return len(s) <= 256 && strings.IndexFunc(s, func(r rune) bool { return !unicode.IsPrint(r) }) < 0
}

func parse(src io.Reader, quick bool) ([]receiver, error) {
	return parseDiscovery(src, quick, nil)
}
func parseDiscovery(src io.Reader, quick bool, first func()) ([]receiver, error) {
	var peers []receiver
	seen := make(map[string]string)
	scanner := bufio.NewScanner(src)
	for scanner.Scan() {
		var p receiver
		if err := json.Unmarshal(scanner.Bytes(), &p); err != nil {
			return nil, fmt.Errorf("设备列表不是有效 JSON 行: %w", err)
		}
		if p.Event != "receiver" {
			continue
		}
		if p.ID == "" || strings.HasPrefix(p.ID, "-") || !printable(p.ID) || strings.ContainsAny(p.ID, " /\\") || !printable(p.Name) {
			return nil, errors.New("设备标识或名称无效")
		}
		if old, ok := seen[p.ID]; ok {
			if old != p.Name {
				return nil, errors.New("同一设备标识出现多个名称，请重新选择")
			}
			continue
		}
		if len(peers) == 0 && first != nil {
			first()
		}
		seen[p.ID] = p.Name
		peers = append(peers, p)
		if quick {
			break
		}
	}
	if err := scanner.Err(); err != nil {
		return nil, err
	}
	if len(peers) == 0 {
		return nil, errors.New("未发现接收设备，请检查接收设置和无线后端")
	}
	return peers, nil
}

type photo struct {
	path          string
	info          os.FileInfo
	width, height int
	playback      *playbackSelection
}

func inspect(path string) (photo, error) {
	p, f, err := openPhoto(path)
	if err == nil {
		f.Close()
	}
	return p, err
}

func sameFileVersion(a, b os.FileInfo) bool {
	return os.SameFile(a, b) && a.Size() == b.Size() && a.ModTime().Equal(b.ModTime())
}

func openPhoto(path string) (photo, *os.File, error) {
	var p photo
	abs, err := filepath.Abs(path)
	if err != nil {
		return p, nil, err
	}
	ext := strings.ToLower(filepath.Ext(abs))
	if (ext != ".jpg" && ext != ".jpeg") || !printable(filepath.Base(abs)) {
		return p, nil, errors.New("仅支持 JPEG")
	}
	info, err := os.Lstat(abs)
	if err != nil {
		return p, nil, err
	}
	if !info.Mode().IsRegular() {
		return p, nil, errors.New("请选择普通文件")
	}
	f, err := os.Open(abs)
	if err != nil {
		return p, nil, err
	}
	opened, err := f.Stat()
	if err != nil || !sameFileVersion(info, opened) {
		f.Close()
		return p, nil, errors.New("打开时照片已变化")
	}
	cfg, err := jpeg.DecodeConfig(f)
	if err != nil {
		f.Close()
		return p, nil, fmt.Errorf("无法解析 JPEG 头: %w", err)
	}
	return photo{path: abs, info: opened, width: cfg.Width, height: cfg.Height}, f, nil
}

var browseStopGrace = 1500 * time.Millisecond

func stopCmd(cmd *exec.Cmd, grace time.Duration, ctx context.Context) error {
	done := make(chan error, 1)
	go func() { done <- cmd.Wait() }()
	_ = cmd.Process.Signal(syscall.SIGTERM)
	timer := time.NewTimer(grace)
	defer timer.Stop()
	select {
	case err := <-done:
		return err
	case <-timer.C:
	case <-ctx.Done():
	}
	_ = cmd.Process.Kill()
	return <-done
}

// Owly exposes JSON Lines for discovery; send only has a process exit status.
func browse(ctx context.Context, bin string, seconds int, quick bool) ([]receiver, error) {
	ctx, cancel := context.WithTimeout(ctx, time.Duration(seconds+5)*time.Second)
	defer cancel()
	cmd := backend(ctx, bin, "browse", "--json", "--seconds", fmt.Sprint(seconds))
	cmd.WaitDelay = 2 * time.Second
	pipe, err := cmd.StdoutPipe()
	if err != nil {
		return nil, err
	}
	if err = cmd.Start(); err != nil {
		return nil, err
	}
	stopClose := context.AfterFunc(ctx, func() { _ = pipe.Close() })
	peers, readErr := parseDiscovery(pipe, quick, settings(ctx).discovered)
	stopClose()
	early := quick && readErr == nil
	var waitErr error
	if early {
		waitErr = stopCmd(cmd, browseStopGrace, ctx)
	} else {
		if readErr != nil {
			_ = cmd.Process.Kill()
		}
		waitErr = cmd.Wait()
	}
	if ctx.Err() != nil {
		return nil, context.Cause(ctx)
	}
	if !early && waitErr != nil && (readErr == nil || cmd.ProcessState != nil && cmd.ProcessState.Exited()) {
		return nil, fmt.Errorf("发现设备失败，请检查 Owly 和无线会话: %w", waitErr)
	}
	return peers, readErr
}

var errCancelled = errors.New("已取消")

var errDeclined = errors.New("未收到接收确认，接收端拒绝请求，未重试")

func selectPhotos(paths []string) ([]photo, error) {
	if len(paths) == 0 {
		return nil, errors.New("未选择照片")
	}
	seen := map[string]string{}
	var photos []photo
	for _, path := range paths {
		p, err := inspect(path)
		if err != nil {
			return nil, err
		}
		name := strings.ToLower(filepath.Base(p.path))
		if prev, ok := seen[name]; ok {
			if prev == p.path {
				continue
			}
			return nil, fmt.Errorf("两张照片同名 %q，请分批投送", name)
		}
		seen[name] = p.path
		photos = append(photos, p)
	}
	return photos, nil
}

func send(ctx context.Context, bin string, photos []photo, to receiver, timeout time.Duration, out io.Writer) error {
	args := []string{"send", "--to", to.ID, "--"}
	var pinned *os.File
	for _, p := range photos {
		if view := p.playback; view != nil {
			if len(photos) != 1 {
				return errors.New("回放模式仅支持单张照片")
			}
			path, err := view.backendPath(p)
			if err != nil {
				return err
			}
			defer os.RemoveAll(filepath.Dir(path))
			pinned = view.file
			args = append(args, path)
			continue
		}
		current, err := inspect(p.path)
		if err != nil {
			return err
		}
		if !sameFileVersion(p.info, current.info) {
			return errors.New("照片已变化，取消发送")
		}
		args = append(args, p.path)
	}
	ctx, cancel := context.WithCancelCause(ctx)
	defer cancel(nil)
	// Only acceptance and strictly increasing byte counts extend the idle window.
	timer := time.AfterFunc(timeout, func() { cancel(context.DeadlineExceeded) })
	defer timer.Stop()
	cmd := backend(ctx, bin, args...)
	if pinned != nil {
		cmd.ExtraFiles = []*os.File{pinned}
	}
	meter := &progress{onAccept: settings(ctx).accepted, onComplete: func(elapsed time.Duration) {
		timer.Reset(max(timeout, min(120*time.Second, max(30*time.Second, elapsed/5))+5*time.Second))
	}, out: out, started: time.Now(), touch: func() { timer.Reset(timeout) }}
	cmd.WaitDelay = 2 * time.Second
	cmd.Stderr = meter
	emit(out, "request")
	fmt.Fprintln(out, "已请求 Owly 发送，请查看接收端。")
	err := cmd.Run()
	if !meter.acceptedAt.IsZero() {
		fmt.Fprintf(out, "接受后至发送命令结束用时 %v\n", time.Since(meter.acceptedAt).Round(time.Millisecond))
	}
	if err != nil {
		if ctx.Err() != nil {
			return context.Cause(ctx)
		}
		detail := meter.summary()
		var status *exec.ExitError
		if errors.As(err, &status) && status.ExitCode() == 1 {
			if detail != "" {
				return fmt.Errorf("%w（后端日志: %s）", errDeclined, detail)
			}
			return errDeclined
		}
		if detail != "" {
			return fmt.Errorf("Owly 未正常完成，接收结果未知（后端日志: %s）: %w", detail, err)
		}
		return fmt.Errorf("Owly 未正常完成，接收结果未知: %w", err)
	}
	return nil
}

func run(ctx context.Context, bin string, photos []photo, scanner controls, out io.Writer, seconds int, timeout time.Duration, quick bool) error {
	for _, p := range photos {
		fmt.Fprintf(out, "照片 %q · %d×%d · %d 字节\n", filepath.Base(p.path), p.width, p.height, p.info.Size())
	}
	emit(out, "search")
	fmt.Fprintln(out, "查找附近接收设备…")
	start := time.Now()
	peers, err := browse(ctx, bin, seconds, quick)
	fmt.Fprintf(out, "发现阶段用时 %v\n", time.Since(start).Round(time.Millisecond))
	if quick && err == nil {
		fmt.Fprintln(out, "只列出首个响应设备。请核对名称与标识，设备不符请取消。")
	}
	if err != nil {
		return err
	}
	for i, r := range peers {
		fmt.Fprintf(out, "%d. %q [%s]\n", i+1, r.Name, r.ID)
	}

	emit(out, "select")
	r, err := scanner.destination(peers, out)
	if err != nil {
		return err
	}
	fmt.Fprintf(out, "将 %d 张原图（含原始元数据）发给 %q [%s]，", len(photos), r.Name, r.ID)
	if !scanner.confirm(out) {
		return errCancelled
	}
	if err = send(ctx, bin, photos, r, timeout, out); err != nil {
		if errors.Is(err, context.DeadlineExceeded) {
			return fmt.Errorf("投送长时间无进展，请核对接收结果，未自动重试: %w", err)
		}
		return err
	}
	fmt.Fprintln(out, "Owly 报告投送完成。请在接收端确认文件。")
	return nil
}

func main() {
	status := flag.Bool("status", false, "标准输出只写图层事件，提示改用标准错误")
	quick := flag.Bool("quick", false, "首个设备响应后停止搜索，仍需选择和确认")
	seconds := flag.Int("seconds", 10, "发现时长（秒，1–60）")
	timeout := flag.Duration("timeout", 90*time.Second, "等待接受或字节数增长的最长时间")
	radio := flag.Bool("radio", false, "由 Nova 临时管理 Owly 无线会话，可能中断普通 Wi-Fi")
	dcim := flag.Bool("dcim", false, "从一个或多个 DCIM 目录选片")
	playback := flag.Bool("playback", false, "实验回放选片，参数为状态文件和按卡槽排列的 DCIM 目录")
	keys := flag.Bool("keys", false, "逐行按键输入 up/down/ok/next/back")
	flag.Parse()
	if flag.NArg() < 1 || (*playback && (*dcim || flag.NArg() < 2 || flag.NArg() > 3)) || *seconds < 1 || *seconds > 60 || *timeout <= 0 {
		fmt.Fprintln(os.Stderr, "nova-send [-keys] [-status] [-quick] [-radio] [-seconds 10] [-timeout 90s] (photo.JPG ... | -dcim DIR ... | -playback STATE DIR1 [DIR2])")
		os.Exit(2)
	}
	var out io.Writer = os.Stdout
	if *status {
		out = statusOutput{Writer: os.Stderr, stream: os.Stdout}
	}
	var source PhotoSource = fileSource(flag.Args())
	if *dcim {
		source = dcimSource(flag.Args())
	} else if *playback {
		source = playbackSource{state: flag.Arg(0), roots: flag.Args()[1:]}
	}
	if err := session(*keys, *radio, source, *seconds, *timeout, *quick, out); err != nil {
		if errors.Is(err, errCancelled) {
			emit(out, "cancel")
		} else {
			emit(out, "error")
		}
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	emit(out, "complete")
}

func session(keys, manage bool, source PhotoSource, seconds int, timeout time.Duration, quick bool, out io.Writer) error {
	scanner := controls{bufio.NewScanner(os.Stdin), keys}
	photos, err := source.Select(scanner, out)
	if err != nil {
		return err
	}
	for _, p := range photos {
		if p.playback != nil {
			defer p.playback.file.Close()
		}
	}
	bin, err := exec.LookPath("owly")
	if err != nil {
		return fmt.Errorf("缺少 Owly: %w", err)
	}
	sigCtx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	ctx, cleanup, err := withBLE(sigCtx, *bleMode, ble.Config{Port: *blePort, Baud: 3000000, Flow: true, IBS: *bleIBS, Version: 3})
	if err != nil {
		return err
	}
	err = runSession(ctx, bin, manage, photos, scanner, out, seconds, timeout, quick, func() { _ = os.Stdin.Close() })
	return errors.Join(err, cleanup())
}

func runSession(parent context.Context, bin string, manage bool, photos []photo, scanner controls, out io.Writer, seconds int, timeout time.Duration, quick bool, closeInput func()) (retErr error) {
	ctx, cancel := context.WithCancelCause(parent)
	defer cancel(nil)
	var radio RadioController
	if manage {
		radio = owlyRadio{}
	}
	if radio != nil {
		closeRadio, err := radio.Start(ctx, bin, cancel)
		if err != nil {
			return err
		}
		defer func() {
			if err := closeRadio(); err != nil {
				if !errors.Is(retErr, errRadioExited) {
					fmt.Fprintf(out, "警告：释放无线会话失败: %v\n", err)
				}
				if retErr == nil || errors.Is(retErr, errCancelled) {
					retErr = err
				}
			}
		}()
	}
	done := make(chan error, 1)
	go func() { done <- run(ctx, bin, photos, scanner, out, seconds, timeout, quick) }()
	select {
	case err := <-done:
		if err != nil && errors.Is(context.Cause(ctx), errRadioExited) {
			return fmt.Errorf("%w，请核对接收结果", context.Cause(ctx))
		}
		return err
	case <-ctx.Done():
		if closeInput != nil {
			closeInput()
		}
		select {
		case <-done:
		case <-time.After(3 * time.Second):
		}
		if cause := context.Cause(ctx); errors.Is(cause, errRadioExited) {
			return fmt.Errorf("%w，请核对接收结果", cause)
		}
		return errors.New("会话中断，请核对接收结果")
	}
}
