package main

import (
	"bufio"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

type entry struct{ path, label string }

// Scan only the camera's DCIM directory and its immediate album directories.
func catalog(roots []string) ([]entry, error) {
	var list []entry
	for i, root := range roots {
		info, err := os.Lstat(root)
		if err != nil {
			return nil, err
		}
		if !info.IsDir() {
			return nil, errors.New("请选择 DCIM 目录")
		}
		var scan func(string, bool) error
		scan = func(dir string, nested bool) error {
			files, err := os.ReadDir(dir)
			if err != nil {
				return err
			}
			for _, f := range files {
				name := f.Name()
				if strings.HasPrefix(name, ".") || !printable(name) || f.Type()&os.ModeSymlink != 0 {
					continue
				}
				path := filepath.Join(dir, name)
				if f.IsDir() {
					if !nested {
						if err := scan(path, true); err != nil {
							return err
						}
					}
					continue
				}
				ext := strings.ToLower(filepath.Ext(name))
				if f.Type().IsRegular() && (ext == ".jpg" || ext == ".jpeg") {
					rel, err := filepath.Rel(root, path)
					if err != nil {
						return err
					}
					list = append(list, entry{path, fmt.Sprintf("卡%d / %s", i+1, rel)})
				}
			}
			return nil
		}
		if err := scan(root, false); err != nil {
			return nil, err
		}
	}
	if len(list) == 0 {
		return nil, errors.New("目录内没有 JPEG")
	}
	sort.Slice(list, func(i, j int) bool { return list[i].label > list[j].label })
	return list, nil
}

func pick(list []entry, in *bufio.Scanner, out io.Writer) ([]string, error) {
	const page = 8
	start := 0
	for {
		for i := start; i < min(start+page, len(list)); i++ {
			fmt.Fprintf(out, "%d. %s\n", i+1, list[i].label)
		}
		fmt.Fprint(out, "选片（序号用空格分隔，n/p 翻页，回车取消）> ")
		if !in.Scan() {
			return nil, errCancelled
		}
		line := strings.TrimSpace(in.Text())
		switch line {
		case "n":
			if start+page < len(list) {
				start += page
			}
			continue
		case "p":
			start = max(0, start-page)
			continue
		case "":
			return nil, errCancelled
		}
		var paths []string
		for _, v := range strings.Fields(line) {
			k, e := strconv.Atoi(v)
			if e != nil || k < 1 || k > len(list) {
				return nil, errors.New("照片序号无效")
			}
			paths = append(paths, list[k-1].path)
		}
		return paths, nil
	}
}

// PhotoSource resolves the current selection before any radio is started.
type PhotoSource interface {
	Select(controls, io.Writer) ([]photo, error)
}
type fileSource []string

func (f fileSource) Select(controls, io.Writer) ([]photo, error) { return selectPhotos(f) }

type dcimSource []string

func (d dcimSource) Select(c controls, out io.Writer) ([]photo, error) {
	list, err := catalog(d)
	if err != nil {
		return nil, err
	}
	paths, err := c.photos(list, out)
	if err != nil {
		return nil, err
	}
	return selectPhotos(paths)
}
