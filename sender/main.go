// Nova sender: user-selected JPEGs, one confirmed receiver, no relay.
package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"image/jpeg"
	"io"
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

func parse(src io.Reader) ([]receiver, error) {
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
		seen[p.ID] = p.Name
		peers = append(peers, p)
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
}

func inspect(path string) (photo, error) {
	var p photo
	abs, err := filepath.Abs(path)
	if err != nil {
		return p, err
	}
	ext := strings.ToLower(filepath.Ext(abs))
	if (ext != ".jpg" && ext != ".jpeg") || !printable(filepath.Base(abs)) {
		return p, errors.New("仅支持 JPEG")
	}
	info, err := os.Lstat(abs)
	if err != nil {
		return p, err
	}
	if !info.Mode().IsRegular() {
		return p, errors.New("请选择普通文件")
	}
	f, err := os.Open(abs)
	if err != nil {
		return p, err
	}
	defer f.Close()
	cfg, err := jpeg.DecodeConfig(f)
	if err != nil {
		return p, fmt.Errorf("无法解析 JPEG 头: %w", err)
	}
	return photo{abs, info, cfg.Width, cfg.Height}, nil
}

// Owly exposes JSON Lines for discovery; send only has a process exit status.
func browse(ctx context.Context, bin string, seconds int) ([]receiver, error) {
	ctx, cancel := context.WithTimeout(ctx, time.Duration(seconds+5)*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, bin, "browse", "--json", "--seconds", fmt.Sprint(seconds))
	cmd.WaitDelay = 2 * time.Second
	var buf bytes.Buffer
	cmd.Stdout = &buf
	if err := cmd.Run(); err != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, fmt.Errorf("发现设备失败，请检查 Owly 和无线会话: %w", err)
	}
	return parse(&buf)
}

var errDeclined = errors.New("对方拒绝接收，未重试")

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
	for _, p := range photos {
		current, err := inspect(p.path)
		if err != nil {
			return err
		}
		if !os.SameFile(p.info, current.info) || p.info.Size() != current.info.Size() || !p.info.ModTime().Equal(current.info.ModTime()) {
			return errors.New("照片已变化，取消发送")
		}
		args = append(args, p.path)
	}
	ctx, cancel := context.WithCancelCause(ctx)
	defer cancel(nil)
	// Only acceptance and strictly increasing byte counts extend the idle window.
	timer := time.AfterFunc(timeout, func() { cancel(context.DeadlineExceeded) })
	defer timer.Stop()
	cmd := exec.CommandContext(ctx, bin, args...)
	cmd.Stderr = &progress{out: out, touch: func() { timer.Reset(timeout) }}
	cmd.WaitDelay = 2 * time.Second
	if err := cmd.Run(); err != nil {
		if ctx.Err() != nil {
			return context.Cause(ctx)
		}
		var status *exec.ExitError
		if errors.As(err, &status) && status.ExitCode() == 1 {
			return errDeclined
		}
		return fmt.Errorf("Owly 未正常完成，接收结果未知: %w", err)
	}
	return nil
}

func run(ctx context.Context, bin string, photos []photo, scanner *bufio.Scanner, out io.Writer, seconds int, timeout time.Duration) error {
	for _, p := range photos {
		fmt.Fprintf(out, "照片 %q · %d×%d · %d 字节\n", filepath.Base(p.path), p.width, p.height, p.info.Size())
	}
	fmt.Fprintln(out, "查找附近接收设备…")
	peers, err := browse(ctx, bin, seconds)
	if err != nil {
		return err
	}
	for i, r := range peers {
		fmt.Fprintf(out, "%d. %q [%s]\n", i+1, r.Name, r.ID)
	}

	fmt.Fprint(out, "选择序号，回车取消 > ")
	if !scanner.Scan() {
		return errors.New("已取消")
	}
	choice := strings.TrimSpace(scanner.Text())
	for i, r := range peers {
		if choice != fmt.Sprint(i+1) {
			continue
		}
		fmt.Fprintf(out, "将 %d 张原图（含原始元数据）发给 %q [%s]，输入 YES 确认 > ", len(photos), r.Name, r.ID)
		if !scanner.Scan() || scanner.Text() != "YES" {
			return errors.New("已取消")
		}
		fmt.Fprintln(out, "已请求 Owly 发送，请查看接收端。")
		if err = send(ctx, bin, photos, r, timeout, out); err != nil {
			if errors.Is(err, context.DeadlineExceeded) {
				return fmt.Errorf("投送长时间无进展，请核对接收结果，未自动重试: %w", err)
			}
			return err
		}
		fmt.Fprintln(out, "Owly 报告投送完成。请在接收端确认文件。")
		return nil
	}
	return errors.New("未选择有效设备")
}

func main() {
	seconds := flag.Int("seconds", 10, "发现时长（秒，1–60）")
	timeout := flag.Duration("timeout", 90*time.Second, "等待接受或字节数增长的最长时间")
	radio := flag.Bool("radio", false, "由 Nova 临时管理 Owly 无线会话，可能中断普通 Wi-Fi")
	dcim := flag.Bool("dcim", false, "从一个或多个 DCIM 目录选片")
	flag.Parse()
	if flag.NArg() < 1 || *seconds < 1 || *seconds > 60 || *timeout <= 0 {
		fmt.Fprintln(os.Stderr, "nova-send [-dcim] [-radio] [-seconds 10] [-timeout 90s] photo.JPG ...")
		os.Exit(2)
	}
	if err := session(*dcim, *radio, flag.Args(), *seconds, *timeout); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func session(dcim, manage bool, paths []string, seconds int, timeout time.Duration) error {
	scanner := bufio.NewScanner(os.Stdin)
	if dcim {
		list, err := catalog(paths)
		if err != nil {
			return err
		}
		paths, err = pick(list, scanner, os.Stdout)
		if err != nil {
			return err
		}
	}
	photos, err := selectPhotos(paths)
	if err != nil {
		return err
	}
	bin, err := exec.LookPath("owly")
	if err != nil {
		return fmt.Errorf("缺少 Owly: %w", err)
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	if manage {
		closeRadio, err := startRadio(ctx, bin, cancel)
		if err != nil {
			return err
		}
		defer closeRadio()
	}
	done := make(chan error, 1)
	go func() { done <- run(ctx, bin, photos, scanner, os.Stdout, seconds, timeout) }()
	select {
	case err := <-done:
		return err
	case <-ctx.Done():
		_ = os.Stdin.Close()
		select {
		case <-done:
		case <-time.After(3 * time.Second):
		}
		return errors.New("会话中断，请核对接收结果")
	}
}
