package main

import (
	"fmt"
	"io"
	"regexp"
	"strconv"
)

var byteCount = regexp.MustCompile(`^([0-9]+) / ([0-9]+) bytes$`)

// Owly 0.5 emits CR-delimited progress on stderr. Ignore other diagnostics,
// including untrusted peer names, and never use progress as a success signal.
type progress struct {
	out      io.Writer
	line     []byte
	accepted bool
	last     int
	high     uint64
	touch    func()
}

func (p *progress) Write(b []byte) (int, error) {
	for _, c := range b {
		if c != '\r' && c != '\n' {
			if len(p.line) < 128 {
				p.line = append(p.line, c)
			}
			continue
		}
		line := string(p.line)
		p.line = p.line[:0]
		if line == "accepted" && !p.accepted {
			fmt.Fprintln(p.out, "对方已接受")
			p.accepted = true
			if p.touch != nil {
				p.touch()
			}
			continue
		}
		if !p.accepted {
			continue
		}
		m := byteCount.FindStringSubmatch(line)
		if m == nil {
			continue
		}
		sent, e := strconv.ParseUint(m[1], 10, 56)
		total, t := strconv.ParseUint(m[2], 10, 56)
		if e != nil || t != nil || total == 0 || sent > total {
			continue
		}
		if sent > p.high {
			p.high = sent
			if p.touch != nil {
				p.touch()
			}
		}
		pct := int(sent * 100 / total)
		if pct > p.last {
			fmt.Fprintf(p.out, "已发送 %d%%（%d / %d 字节）\n", pct, sent, total)
			p.last = pct
		}
	}
	return len(b), nil
}
