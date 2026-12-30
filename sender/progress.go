package main

import (
	"fmt"
	"io"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"
)

var byteCount = regexp.MustCompile(`^([0-9]+) / ([0-9]+) bytes$`)

const (
	maxDiagLines = 4
	maxDiagRunes = 160
)

func sanitizeDiag(s string) string {
	var b strings.Builder
	b.Grow(min(len(s), maxDiagRunes))
	runes := 0
	space := false
	for i := 0; i < len(s) && runes < maxDiagRunes; {
		if s[i] == 0x1b && i+1 < len(s) && s[i+1] == '[' {
			i += 2
			for i < len(s) && (s[i] < 0x40 || s[i] > 0x7e) {
				i++
			}
			if i < len(s) {
				i++
			}
			continue
		}
		r, size := utf8.DecodeRuneInString(s[i:])
		i += size
		if !unicode.IsPrint(r) || unicode.IsSpace(r) {
			if b.Len() > 0 {
				space = true
			}
			continue
		}
		if space {
			b.WriteByte(' ')
			runes++
			space = false
			if runes >= maxDiagRunes {
				break
			}
		}
		b.WriteRune(r)
		runes++
	}
	return b.String()
}

type diagLog struct {
	lines []string
}

func (d *diagLog) add(raw string) {
	s := sanitizeDiag(raw)
	if s == "" {
		return
	}
	if len(d.lines) > 0 && d.lines[len(d.lines)-1] == s {
		return
	}
	if len(d.lines) >= maxDiagLines {
		copy(d.lines, d.lines[1:])
		d.lines[len(d.lines)-1] = s
		return
	}
	d.lines = append(d.lines, s)
}

func (d *diagLog) summary() string {
	return strings.Join(d.lines, "; ")
}

type diagWriter struct {
	mu   sync.Mutex
	line []byte
	log  diagLog
}

func (w *diagWriter) Write(b []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	for _, c := range b {
		if c != '\r' && c != '\n' {
			if len(w.line) < 256 {
				w.line = append(w.line, c)
			}
			continue
		}
		w.log.add(string(w.line))
		w.line = w.line[:0]
	}
	return len(b), nil
}

func (w *diagWriter) summary() string {
	w.mu.Lock()
	defer w.mu.Unlock()
	if len(w.line) > 0 {
		w.log.add(string(w.line))
		w.line = w.line[:0]
	}
	return w.log.summary()
}

// Owly 0.5 emits CR-delimited progress on stderr. Ignore other diagnostics
// during streaming output, keeping a bounded sanitized tail only for non-zero
// exit errors, and never use progress as a success signal.
type progress struct {
	onAccept            func()
	onComplete          func(time.Duration)
	out                 io.Writer
	line                []byte
	accepted            bool
	started, acceptedAt time.Time
	last                int
	high                uint64
	touch               func()
	diag                diagLog
}

func (p *progress) Write(b []byte) (int, error) {
	for _, c := range b {
		if c != '\r' && c != '\n' {
			if len(p.line) < 256 {
				p.line = append(p.line, c)
			}
			continue
		}
		line := string(p.line)
		p.line = p.line[:0]
		if line == "accepted" {
			if !p.accepted {
				p.acceptedAt = time.Now()
				fmt.Fprintln(p.out, "对方已接受")
				if !p.started.IsZero() {
					fmt.Fprintf(p.out, "再次查找设备及等待接受用时 %v\n", p.acceptedAt.Sub(p.started).Round(time.Millisecond))
				}
				p.accepted = true
				if p.onAccept != nil {
					p.onAccept()
				}
				emit(p.out, "accepted")
				if p.touch != nil {
					p.touch()
				}
			}
			continue
		}
		m := byteCount.FindStringSubmatch(line)
		if m != nil {
			if !p.accepted {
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
			if sent == total && p.onComplete != nil {
				p.onComplete(time.Since(p.acceptedAt))
				p.onComplete = nil
			}
			pct := int(sent * 100 / total)
			if pct > p.last {
				fmt.Fprintf(p.out, "已发送 %d%%（%d / %d 字节）\n", pct, sent, total)
				p.last = pct
				emit(p.out, fmt.Sprintf("progress %d", pct))
			}
			continue
		}
		p.diag.add(line)
	}
	return len(b), nil
}

func (p *progress) summary() string {
	if len(p.line) > 0 {
		line := string(p.line)
		p.line = p.line[:0]
		if line != "accepted" && !byteCount.MatchString(line) {
			p.diag.add(line)
		}
	}
	return p.diag.summary()
}
