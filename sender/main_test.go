package main

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"image"
	"image/jpeg"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const peers = `{"event":"ready"}
{"event":"receiver","id":"ab12","name":"iPhone","address":"[fe80::1%4]:8770"}
{"event":"receiver","id":"ab12","name":"iPhone"}
{"event":"receiver","id":"cd34","name":"iPhone"}
`

func TestBrowse(t *testing.T) {
	p, e := parse(strings.NewReader(peers), false)
	if e != nil || len(p) != 2 || p[1].ID != "cd34" {
		t.Fatal(p, e)
	}
	for _, bad := range []string{"", "oops", `{"event":"receiver","id":"-x"}`, `{"event":"receiver","id":"a\nb"}`} {
		if _, e := parse(strings.NewReader(bad), false); e == nil {
			t.Fatal(bad)
		}
	}
}
func sample(t *testing.T) string {
	path := filepath.Join(t.TempDir(), "A B.JPG")
	f, e := os.Create(path)
	if e != nil {
		t.Fatal(e)
	}
	if e = jpeg.Encode(f, image.NewRGBA(image.Rect(0, 0, 8, 8)), nil); e != nil {
		t.Fatal(e)
	}
	f.Close()
	return path
}
func TestFlow(t *testing.T) {
	path := sample(t)
	for _, c := range []struct {
		input string
		sent  bool
		fail  bool
		ok    bool
	}{
		{"2\nYES\n", true, false, true}, {"1\nNO\n", false, false, false}, {"3\nYES\n", false, false, false}, {"2\nYES\n", true, true, false}, {"", false, false, false}} {
		dir := t.TempDir()
		bin := filepath.Join(dir, "owly")
		t.Setenv("LOGFILE", filepath.Join(dir, "out"))
		script := "#!/bin/sh\ncase $1 in\nbrowse) cat <<'EOF2'\n" + peers + "EOF2\n;;\nsend) printf '%s\\n' \"$@\" > \"$LOGFILE\"; exit " + map[bool]string{true: "1", false: "0"}[c.fail] + ";;\n*) exit 2;; esac\n"
		if e := os.WriteFile(bin, []byte(script), 0700); e != nil {
			t.Fatal(e)
		}
		var out bytes.Buffer
		photos, err := selectPhotos([]string{path})
		if err != nil {
			t.Fatal(err)
		}
		e := run(context.Background(), bin, photos, controls{Scanner: bufio.NewScanner(strings.NewReader(c.input))}, &out, 1, time.Second, false)
		got, err := os.ReadFile(os.Getenv("LOGFILE"))
		if (e == nil) != c.ok || (err == nil) != c.sent || c.sent && string(got) != "send\n--to\ncd34\n--\n"+path+"\n" {
			t.Fatalf("%+v %v %s %s", c, e, got, out.String())
		}
	}
}

func TestChangedFile(t *testing.T) {
	path := sample(t)
	p, e := inspect(path)
	if e != nil {
		t.Fatal(e)
	}
	os.WriteFile(path, []byte("incomplete"), 0600)
	if send(context.Background(), "/bin/true", []photo{p}, receiver{}, time.Second, io.Discard) == nil {
		t.Fatal("changed file accepted")
	}
}
func TestTimeout(t *testing.T) {
	bin := filepath.Join(t.TempDir(), "owly")
	os.WriteFile(bin, []byte("#!/bin/sh\nexec sleep 10\n"), 0700)
	p, e := inspect(sample(t))
	if e != nil {
		t.Fatal(e)
	}
	if send(context.Background(), bin, []photo{p}, receiver{}, 50*time.Millisecond, io.Discard) != context.DeadlineExceeded {
		t.Fatal("missing timeout")
	}
}
func TestRadio(t *testing.T) {
	if radioStopGrace != 12*time.Second {
		t.Fatalf("radioStopGrace=%v, want 12s", radioStopGrace)
	}
	dir := t.TempDir()
	bin := filepath.Join(dir, "owly")
	marker := filepath.Join(dir, "cleaned")
	script := "#!/bin/sh\ntrap 'kill \"$pid\" 2>/dev/null; touch \"" + marker + "\"; exit 0' TERM\nsleep 20 >/dev/null 2>&1 & pid=$!\necho '{\"event\":\"ready\"}'\nwait \"$pid\"\n"
	if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancelCause(context.Background())
	defer cancel(nil)
	cleanup, e := startRadio(ctx, bin, cancel)
	if e != nil {
		t.Fatal(e)
	}
	if err := cleanup(); err != nil {
		t.Fatalf("expected clean radio hand-back, got %v", err)
	}
	if _, err := os.Stat(marker); err != nil {
		t.Fatalf("graceful SIGTERM cleanup did not run: %v", err)
	}
	if ctx.Err() != nil {
		t.Fatalf("intentional closeRadio should not cancel ctx: %v", context.Cause(ctx))
	}
}

func TestRadioCloseFailureAndTimeout(t *testing.T) {
	t.Run("nonzero_exit_surfaces_stderr", func(t *testing.T) {
		bin := filepath.Join(t.TempDir(), "owly")
		script := "#!/bin/sh\ntrap 'kill \"$pid\" 2>/dev/null; echo \"owly: release failed\" >&2; exit 2' TERM\nsleep 20 >/dev/null 2>&1 & pid=$!\necho '{\"event\":\"ready\"}'\nwait \"$pid\"\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithCancelCause(context.Background())
		defer cancel(nil)
		cleanup, err := startRadio(ctx, bin, cancel)
		if err != nil {
			t.Fatal(err)
		}
		err = cleanup()
		if err == nil || !strings.Contains(err.Error(), "释放失败") || !strings.Contains(err.Error(), "owly: release failed") {
			t.Fatalf("unexpected closeRadio error: %v", err)
		}
	})

	t.Run("grace_timeout_escalates_to_sigkill", func(t *testing.T) {
		oldGrace := radioStopGrace
		radioStopGrace = 150 * time.Millisecond
		defer func() { radioStopGrace = oldGrace }()

		bin := filepath.Join(t.TempDir(), "owly")
		script := "#!/bin/sh\ntrap '' TERM\necho '{\"event\":\"ready\"}'\nexec sleep 20\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithCancelCause(context.Background())
		defer cancel(nil)
		cleanup, err := startRadio(ctx, bin, cancel)
		if err != nil {
			t.Fatal(err)
		}
		start := time.Now()
		err = cleanup()
		if err == nil || !strings.Contains(err.Error(), "释放超时") {
			t.Fatalf("expected timeout error, got %v", err)
		}
		if time.Since(start) > 2*time.Second {
			t.Fatalf("closeRadio took too long: %v", time.Since(start))
		}
	})
}

func TestRadioUnexpectedExitVsUserCancel(t *testing.T) {
	path := sample(t)
	photos, err := selectPhotos([]string{path})
	if err != nil {
		t.Fatal(err)
	}

	t.Run("unexpected_radio_exit", func(t *testing.T) {
		bin := filepath.Join(t.TempDir(), "owly")
		script := `#!/bin/sh
case $1 in
radio)
  echo '{"event":"ready"}'
  sleep 0.08
  echo 'owly: the radio went down: link lost' >&2
  exit 1
  ;;
browse)
  exec sleep 5
  ;;
*) exit 2 ;;
esac
`
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		var out bytes.Buffer
		err := runSession(context.Background(), bin, true, photos, controls{Scanner: bufio.NewScanner(strings.NewReader(""))}, &out, 5, time.Second, false, nil)
		if !errors.Is(err, errRadioExited) {
			t.Fatalf("expected errRadioExited, got %v", err)
		}
		if !strings.Contains(err.Error(), "link lost") || strings.Contains(err.Error(), "会话中断") {
			t.Fatalf("unexpected error text: %v", err)
		}
	})

	t.Run("user_cancel_distinct_from_radio_drop", func(t *testing.T) {
		dir := t.TempDir()
		bin := filepath.Join(dir, "owly")
		marker := filepath.Join(dir, "released")
		script := "#!/bin/sh\ncase $1 in\nradio)\n  trap 'kill \"$pid\" 2>/dev/null; touch \"" + marker + "\"; exit 0' TERM\n  sleep 20 >/dev/null 2>&1 & pid=$!\n  echo '{\"event\":\"ready\"}'\n  wait \"$pid\"\n  ;;\nbrowse)\n  exec sleep 5\n  ;;\n*) exit 2 ;;\nesac\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		parent, cancel := context.WithCancel(context.Background())
		go func() {
			time.Sleep(80 * time.Millisecond)
			cancel()
		}()
		var out bytes.Buffer
		err := runSession(parent, bin, true, photos, controls{Scanner: bufio.NewScanner(strings.NewReader(""))}, &out, 5, time.Second, false, nil)
		if err == nil || errors.Is(err, errRadioExited) || !strings.Contains(err.Error(), "会话中断") {
			t.Fatalf("expected user-cancel interruption, got %v", err)
		}
		if _, statErr := os.Stat(marker); statErr != nil {
			t.Fatalf("radio was not cleanly released on user cancel: %v", statErr)
		}
	})

	t.Run("close_radio_failure_logged_and_returned", func(t *testing.T) {
		bin := filepath.Join(t.TempDir(), "owly")
		script := "#!/bin/sh\ncase $1 in\nradio)\n  trap 'kill \"$pid\" 2>/dev/null; echo \"restore failed\" >&2; exit 2' TERM\n  sleep 20 >/dev/null 2>&1 & pid=$!\n  echo '{\"event\":\"ready\"}'\n  wait \"$pid\"\n  ;;\nbrowse)\n  cat <<'EOF2'\n" + peers + "EOF2\n  ;;\nsend)\n  exit 0\n  ;;\n*) exit 2 ;;\nesac\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		var out bytes.Buffer
		err := runSession(context.Background(), bin, true, photos, controls{Scanner: bufio.NewScanner(strings.NewReader("1\nYES\n"))}, &out, 2, time.Second, false, nil)
		if err == nil || !strings.Contains(err.Error(), "restore failed") {
			t.Fatalf("expected closeRadio failure to surface, got err=%v out=%s", err, out.String())
		}
		if !strings.Contains(out.String(), "释放无线会话失败") {
			t.Fatalf("expected warning logged to out, got %s", out.String())
		}
	})
}

func TestBatch(t *testing.T) {
	a := sample(t)
	b := sample(t)
	if _, err := selectPhotos([]string{a, b}); err == nil {
		t.Fatal("same basename")
	}
	c := filepath.Join(filepath.Dir(b), "second.JPG")
	if err := os.Rename(b, c); err != nil {
		t.Fatal(err)
	}
	photos, err := selectPhotos([]string{a, c, a})
	if err != nil || len(photos) != 2 {
		t.Fatal(photos, err)
	}
	bin := filepath.Join(t.TempDir(), "owly")
	if err = os.WriteFile(bin, []byte("#!/bin/sh\n[ \"$#\" = 6 ] || exit 2\nexit 1\n"), 0700); err != nil {
		t.Fatal(err)
	}
	if !errors.Is(send(context.Background(), bin, photos, receiver{ID: "123"}, time.Second, io.Discard), errDeclined) {
		t.Fatal("decline was not recognized")
	}
}

func TestPicker(t *testing.T) {
	root := t.TempDir()
	for _, name := range []string{"100", "101"} {
		d := filepath.Join(root, name)
		if err := os.Mkdir(d, 0700); err != nil {
			t.Fatal(err)
		}
		for _, n := range []string{"1.JPG", "2.jpeg", "3.jpg", "4.jpg", "5.jpg", "6.RW2", ".hidden.jpg"} {
			if err := os.WriteFile(filepath.Join(d, n), nil, 0600); err != nil {
				t.Fatal(err)
			}
		}
	}
	if err := os.Symlink(sample(t), filepath.Join(root, "link.jpg")); err != nil {
		t.Fatal(err)
	}
	list, err := catalog([]string{root})
	if err != nil || len(list) != 10 {
		t.Fatal(err, list)
	}
	in := bufio.NewScanner(strings.NewReader("n\np\nn\n1 10\nYES\n"))
	paths, err := pick(list, in, io.Discard)
	if err != nil || len(paths) != 2 || paths[1] != list[9].path || !in.Scan() || in.Text() != "YES" {
		t.Fatal(err, paths)
	}
	for _, line := range []string{"", "0", "11", "1 -1"} {
		if _, err := pick(list, bufio.NewScanner(strings.NewReader(line)), io.Discard); err == nil {
			t.Fatal(line)
		}
	}
}
func TestProgress(t *testing.T) {
	var out bytes.Buffer
	p := progress{out: &out}
	for _, s := range []string{"1 / 1 bytes\racc", "epted\n\r5 / ", "10 bytes\r5 / 10 bytes\r11 / 10 bytes\r1 / 0 bytes\r10 / 10 bytes\n"} {
		p.Write([]byte(s))
	}
	if strings.Count(out.String(), "%") != 2 || !strings.Contains(out.String(), "50%") || !strings.Contains(out.String(), "100%") {
		t.Fatal(out.String())
	}
}

func TestSlowTransfer(t *testing.T) {
	p, err := inspect(sample(t))
	if err != nil {
		t.Fatal(err)
	}
	bin := filepath.Join(t.TempDir(), "mock")
	// Total duration exceeds timeout, but the byte counter advances below 1%.
	script := `#!/bin/sh
printf 'accepted\n' >&2
for n in 1 2 3 4 5; do
 sleep .10
 printf '%s / 10000 bytes\r' "$n" >&2
done
`
	if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	if err := send(context.Background(), bin, []photo{p}, receiver{}, 350*time.Millisecond, io.Discard); err != nil {
		t.Fatal(err)
	}
}
func TestNoRenewalOnRepeatedProgress(t *testing.T) {
	count := 0
	p := progress{out: io.Discard, touch: func() { count++ }}
	io.WriteString(&p, "accepted\naccepted\n10 / 100 bytes\r10 / 100 bytes\r9 / 100 bytes\r200 / 100 bytes\r")
	if count != 2 {
		t.Fatal(count)
	}
}

func TestQuickBrowse(t *testing.T) {
	bin := filepath.Join(t.TempDir(), "owly")
	script := "#!/bin/sh\nprintf '%s\\n' '" + strings.Split(peers, "\n")[0] + "' '" + strings.Split(peers, "\n")[1] + "'\nexec sleep 6\n"
	if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	got, err := browse(ctx, bin, 8, true)
	if err != nil || len(got) != 1 || got[0].ID != "ab12" {
		t.Fatal(got, err)
	}
}

func TestQuickCancel(t *testing.T) {
	bin := filepath.Join(t.TempDir(), "owly")
	marker := bin + ".sent"
	script := "#!/bin/sh\nif [ \"$1\" = send ]; then touch " + marker + "; exit; fi\ncat <<'EOF2'\n" + peers + "EOF2\n"
	if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	photos, err := selectPhotos([]string{sample(t)})
	if err != nil {
		t.Fatal(err)
	}
	err = run(context.Background(), bin, photos, controls{Scanner: bufio.NewScanner(strings.NewReader("1\nNO\n"))}, io.Discard, 2, time.Second, true)
	if _, stat := os.Stat(marker); err == nil || !os.IsNotExist(stat) {
		t.Fatal(err, stat)
	}
}

func TestQuickBrowseGracefulStop(t *testing.T) {
	if browseStopGrace != 1500*time.Millisecond {
		t.Fatalf("browseStopGrace=%v, want 1.5s", browseStopGrace)
	}

	t.Run("sigterm_cleanup_runs", func(t *testing.T) {
		dir := t.TempDir()
		bin := filepath.Join(dir, "owly")
		marker := filepath.Join(dir, "ble-unregistered")
		script := "#!/bin/sh\ntrap 'kill \"$pid\" 2>/dev/null; touch \"" + marker + "\"; exit 0' TERM\nsleep 20 >/dev/null 2>&1 & pid=$!\nprintf '%s\\n' '" + strings.Split(peers, "\n")[0] + "' '" + strings.Split(peers, "\n")[1] + "'\nwait \"$pid\"\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer cancel()
		got, err := browse(ctx, bin, 8, true)
		if err != nil || len(got) != 1 || got[0].ID != "ab12" {
			t.Fatalf("got=%v err=%v", got, err)
		}
		if _, statErr := os.Stat(marker); statErr != nil {
			t.Fatalf("expected SIGTERM cleanup marker, got %v", statErr)
		}
	})

	t.Run("sigkill_fallback_after_grace", func(t *testing.T) {
		oldGrace := browseStopGrace
		browseStopGrace = 150 * time.Millisecond
		defer func() { browseStopGrace = oldGrace }()

		bin := filepath.Join(t.TempDir(), "owly")
		script := "#!/bin/sh\ntrap '' TERM\nprintf '%s\\n' '" + strings.Split(peers, "\n")[0] + "' '" + strings.Split(peers, "\n")[1] + "'\nexec sleep 10\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer cancel()
		start := time.Now()
		got, err := browse(ctx, bin, 8, true)
		if err != nil || len(got) != 1 || got[0].ID != "ab12" {
			t.Fatalf("got=%v err=%v", got, err)
		}
		if elapsed := time.Since(start); elapsed < 100*time.Millisecond || elapsed > 2*time.Second {
			t.Fatalf("unexpected fallback duration: %v", elapsed)
		}
	})
}

func TestSendStderrDiagnostics(t *testing.T) {
	p, err := inspect(sample(t))
	if err != nil {
		t.Fatal(err)
	}

	t.Run("exit1_preserves_errDeclined_and_sanitized_stderr", func(t *testing.T) {
		bin := filepath.Join(t.TempDir(), "owly")
		script := "#!/bin/sh\nprintf 'not advertising over Bluetooth: no adapter\\n\\033[31mpeer timed out\\033[0m\\n' >&2\nexit 1\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		err := send(context.Background(), bin, []photo{p}, receiver{ID: "ab12"}, time.Second, io.Discard)
		if !errors.Is(err, errDeclined) {
			t.Fatalf("expected errDeclined, got %v", err)
		}
		msg := err.Error()
		if !strings.Contains(msg, "未收到接收确认") ||
			!strings.Contains(msg, "not advertising over Bluetooth: no adapter") ||
			!strings.Contains(msg, "peer timed out") ||
			strings.Contains(msg, "\x1b") {
			t.Fatalf("unexpected diagnostic error: %q", msg)
		}
	})

	t.Run("exit2_preserves_trailing_stderr_without_progress_noise", func(t *testing.T) {
		bin := filepath.Join(t.TempDir(), "owly")
		script := "#!/bin/sh\nprintf 'accepted\\n50 / 100 bytes\\rconnection reset by peer' >&2\nexit 2\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		err := send(context.Background(), bin, []photo{p}, receiver{ID: "ab12"}, time.Second, io.Discard)
		if err == nil || errors.Is(err, errDeclined) {
			t.Fatalf("expected non-declined error, got %v", err)
		}
		msg := err.Error()
		if !strings.Contains(msg, "connection reset by peer") || strings.Contains(msg, "50 / 100 bytes") {
			t.Fatalf("unexpected error text: %q", msg)
		}
	})

	t.Run("success_does_not_leak_stderr_to_out", func(t *testing.T) {
		bin := filepath.Join(t.TempDir(), "owly")
		script := "#!/bin/sh\nprintf 'looking for receiver\\naccepted\\n10 / 10 bytes\\n' >&2\nexit 0\n"
		if err := os.WriteFile(bin, []byte(script), 0700); err != nil {
			t.Fatal(err)
		}
		var out bytes.Buffer
		if err := send(context.Background(), bin, []photo{p}, receiver{ID: "ab12"}, time.Second, &out); err != nil {
			t.Fatal(err)
		}
		if strings.Contains(out.String(), "looking for receiver") {
			t.Fatalf("stderr diagnostic leaked into streaming output: %q", out.String())
		}
	})
}
