package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os/exec"
	"syscall"
	"time"
)

func startRadio(ctx context.Context, bin string, cancel context.CancelFunc) (func(), error) {
	cmd := exec.Command(bin, "radio", "up", "--json")
	pipe, err := cmd.StdoutPipe()
	if err != nil {
		return nil, err
	}
	if err = cmd.Start(); err != nil {
		return nil, err
	}
	ready := make(chan bool, 1)
	done := make(chan struct{})
	go func() {
		r := bufio.NewReader(pipe)
		line, err := r.ReadSlice('\n')
		var msg struct{ Event string }
		ready <- err == nil && json.Unmarshal(line, &msg) == nil && msg.Event == "ready"
		_, _ = io.Copy(io.Discard, r)
		_ = cmd.Wait()
		close(done)
		cancel()
	}()
	closeRadio := func() {
		_ = cmd.Process.Signal(syscall.SIGTERM)
		select {
		case <-done:
		case <-time.After(5 * time.Second):
			_ = cmd.Process.Kill()
			_ = pipe.Close()
			<-done
		}
	}
	select {
	case ok := <-ready:
		if ok {
			return closeRadio, nil
		}
	case <-ctx.Done():
	case <-time.After(20 * time.Second):
	}
	closeRadio()
	return nil, errors.New("Owly 无线会话未就绪")
}
