//go:build linux

package main

import (
	"os/exec"
	"syscall"
	"testing"
)

func TestSetParentDeathSignal(t *testing.T) {
	cmd := exec.Command("/bin/true")
	setParentDeathSignal(cmd)
	if cmd.SysProcAttr == nil || cmd.SysProcAttr.Pdeathsig != syscall.SIGTERM {
		t.Fatalf("SysProcAttr=%+v, want Pdeathsig=SIGTERM", cmd.SysProcAttr)
	}
}
