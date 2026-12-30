package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

var (
	radioStartTimeout = 20 * time.Second
	radioStopGrace    = 12 * time.Second
)

var errRadioExited = errors.New("Owly 无线会话意外退出")

func formatRadioError(prefix string, waitErr error, diag string) error {
	switch {
	case diag != "" && waitErr != nil:
		return fmt.Errorf("%s（后端日志: %s）: %w", prefix, diag, waitErr)
	case diag != "":
		return fmt.Errorf("%s（后端日志: %s）", prefix, diag)
	case waitErr != nil:
		return fmt.Errorf("%s: %w", prefix, waitErr)
	default:
		return errors.New(prefix)
	}
}

func wrapRadioExited(waitErr error, diag string) error {
	switch {
	case diag != "" && waitErr != nil:
		return fmt.Errorf("%w（后端日志: %s）: %v", errRadioExited, diag, waitErr)
	case diag != "":
		return fmt.Errorf("%w（后端日志: %s）", errRadioExited, diag)
	case waitErr != nil:
		return fmt.Errorf("%w: %v", errRadioExited, waitErr)
	default:
		return errRadioExited
	}
}

func startRadio(ctx context.Context, bin string, cancel context.CancelCauseFunc) (func() error, error) {
	cmd := exec.Command(bin, "radio", "up", "--json")
	cmd.WaitDelay = 2 * time.Second
	setParentDeathSignal(cmd)
	var stderr diagWriter
	cmd.Stderr = &stderr
	pr, pw, err := os.Pipe()
	if err != nil {
		return nil, err
	}
	cmd.Stdout = pw
	if err = cmd.Start(); err != nil {
		_ = pr.Close()
		_ = pw.Close()
		return nil, err
	}
	_ = pw.Close()
	ready := make(chan bool, 1)
	readyParsed := make(chan struct{})
	done := make(chan struct{})
	var closing atomic.Bool
	var readyOK atomic.Bool
	var waitErr error
	go func() {
		r := bufio.NewReader(pr)
		line, err := r.ReadSlice('\n')
		var msg struct{ Event string }
		ok := err == nil && json.Unmarshal(line, &msg) == nil && msg.Event == "ready"
		if ok {
			readyOK.Store(true)
		}
		close(readyParsed)
		ready <- ok
		_, _ = io.Copy(io.Discard, r)
	}()
	go func() {
		waitErr = cmd.Wait()
		select {
		case <-readyParsed:
		case <-time.After(200 * time.Millisecond):
			_ = pr.Close()
			<-readyParsed
		}
		_ = pr.Close()
		close(done)
		if readyOK.Load() && !closing.Load() && ctx.Err() == nil {
			cancel(wrapRadioExited(waitErr, stderr.summary()))
		}
	}()
	var closeOnce sync.Once
	var closeErr error
	closeRadio := func() error {
		closeOnce.Do(func() {
			select {
			case <-done:
				if waitErr != nil {
					closeErr = formatRadioError("Owly 无线会话释放失败", waitErr, stderr.summary())
				}
				return
			default:
			}
			closing.Store(true)
			_ = cmd.Process.Signal(syscall.SIGTERM)
			timer := time.NewTimer(radioStopGrace)
			defer timer.Stop()
			select {
			case <-done:
				if waitErr != nil {
					closeErr = formatRadioError("Owly 无线会话释放失败", waitErr, stderr.summary())
				}
			case <-timer.C:
				_ = cmd.Process.Kill()
				_ = pr.Close()
				<-done
				closeErr = formatRadioError("Owly 无线会话释放超时，已强制终止", waitErr, stderr.summary())
			}
		})
		return closeErr
	}
	select {
	case ok := <-ready:
		if ok {
			return closeRadio, nil
		}
	case <-ctx.Done():
	case <-time.After(radioStartTimeout):
	}
	_ = closeRadio()
	return nil, formatRadioError("Owly 无线会话未就绪", waitErr, stderr.summary())
}
