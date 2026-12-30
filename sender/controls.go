package main

import (
	"bufio"
	"fmt"
	"io"
	"strings"
)

type controls struct {
	*bufio.Scanner
	keys bool
}

// Each line represents one discrete press. Never let a repeated OK send.
func (c controls) move(pos *int, count int) string {
	if !c.Scan() {
		return "back"
	}
	key := c.Text()
	switch key {
	case "up":
		*pos = max(0, *pos-1)
	case "down":
		*pos = min(count-1, *pos+1)
	case "ok", "next", "back":
	default:
		return "back"
	}
	return key
}

func (c controls) photos(list []entry, out io.Writer) ([]string, error) {
	if !c.keys {
		return pick(list, c.Scanner, out)
	}
	marked := make([]bool, len(list))
	pos, n := 0, 0
	for {
		fmt.Fprintf(out, "选片 %d/%d · %s · %s · 已选 %d 张\n上下浏览，ok 勾选或取消，next 继续，back 退出\n", pos+1, len(list), list[pos].label, map[bool]string{true: "已选", false: "未选"}[marked[pos]], n)
		switch c.move(&pos, len(list)) {
		case "back":
			return nil, errCancelled
		case "ok":
			marked[pos] = !marked[pos]
			if marked[pos] {
				n++
			} else {
				n--
			}
		case "next":
			if n == 0 {
				fmt.Fprintln(out, "请先勾选照片")
				continue
			}
			paths := make([]string, 0, n)
			for i, on := range marked {
				if on {
					paths = append(paths, list[i].path)
				}
			}
			return paths, nil
		}
	}
}

func (c controls) destination(peers []receiver, out io.Writer) (receiver, error) {
	if c.keys {
		pos := 0
		for {
			r := peers[pos]
			fmt.Fprintf(out, "设备 %d/%d · %q [%s]\n上下浏览，ok 选择，back 退出\n", pos+1, len(peers), r.Name, r.ID)
			switch c.move(&pos, len(peers)) {
			case "back":
				return receiver{}, errCancelled
			case "ok":
				return r, nil
			}
		}
	}
	fmt.Fprint(out, "选择序号，回车取消 > ")
	if !c.Scan() || strings.TrimSpace(c.Text()) == "" {
		return receiver{}, errCancelled
	}
	for i, r := range peers {
		if strings.TrimSpace(c.Text()) == fmt.Sprint(i+1) {
			return r, nil
		}
	}
	return receiver{}, fmt.Errorf("未选择有效设备")
}

func (c controls) confirm(out io.Writer) bool {
	if !c.keys {
		fmt.Fprint(out, "输入 YES 确认 > ")
		return c.Scan() && c.Text() == "YES"
	}
	pos := 0
	for {
		fmt.Fprintf(out, "当前选择【%s】 · 上下切换，ok 确认，back 退出\n", [2]string{"取消", "发送"}[pos])
		switch c.move(&pos, 2) {
		case "back":
			return false
		case "ok":
			return pos == 1
		}
	}
}
