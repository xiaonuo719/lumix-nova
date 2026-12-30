package main

import (
	"bytes"
	"io"
	"testing"
)

func TestStatusProgress(t *testing.T) {
	var events bytes.Buffer
	p := progress{out: statusOutput{Writer: io.Discard, stream: &events}}
	io.WriteString(&p, "private name\n100 / 100 bytes\raccepted\n1 / 2 bytes\r2 / 2 bytes\n")
	if got := events.String(); got != "accepted\nprogress 50\nprogress 100\n" {
		t.Fatal(got)
	}
}
