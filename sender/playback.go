package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"unicode/utf8"
)

// The host publishes one complete snapshot by atomic rename. It must change
// the revision even when navigating away and back to the same JPEG.
type playbackSource struct {
	state string
	roots []string
}

type position struct {
	revision uint64
	slot     int
	relative string
}

type playbackSelection struct {
	source playbackSource
	position
	root os.FileInfo
	file *os.File
}

var errPlayback = errors.New("回放选片无效或已变化，请重新选择")

func (s playbackSource) read() (position, error) {
	const limit = 1024
	info, err := os.Lstat(s.state)
	if err != nil || !info.Mode().IsRegular() || info.Size() > limit {
		return position{}, errPlayback
	}
	f, err := os.Open(s.state)
	if err != nil {
		return position{}, errPlayback
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, limit+1))
	if err != nil || len(data) > limit || len(data) == 0 || data[len(data)-1] != '\n' || !utf8.Valid(data) {
		return position{}, errPlayback
	}
	if latest, err := os.Lstat(s.state); err != nil || !sameFileVersion(info, latest) {
		return position{}, errPlayback
	}
	fields := strings.Split(string(data[:len(data)-1]), "\t")
	if len(fields) != 3 || (fields[1] != "1" && fields[1] != "2") {
		return position{}, errPlayback
	}
	rev, err := strconv.ParseUint(fields[0], 10, 64)
	slot := int(fields[1][0] - '0')
	rel := fields[2]
	if err != nil || rev == 0 || slot > len(s.roots) || s.roots[slot-1] == "" || !filepath.IsLocal(rel) ||
		filepath.Clean(rel) != rel || strings.Count(rel, "/") > 1 || strings.Contains(rel, "\\") {
		return position{}, errPlayback
	}
	for _, part := range strings.Split(rel, "/") {
		if strings.HasPrefix(part, ".") || !printable(part) {
			return position{}, errPlayback
		}
	}
	return position{rev, slot, rel}, nil
}

func (s playbackSource) resolve(pos position) (string, os.FileInfo, error) {
	root, err := filepath.Abs(s.roots[pos.slot-1])
	if err != nil {
		return "", nil, errPlayback
	}
	info, err := os.Lstat(root)
	if err != nil || !info.IsDir() {
		return "", nil, errPlayback
	}
	path := filepath.Join(root, pos.relative)
	if album, err := os.Lstat(filepath.Dir(path)); err != nil || !album.IsDir() {
		return "", nil, errPlayback
	}
	return path, info, nil
}

func (s playbackSource) Select(_ controls, out io.Writer) ([]photo, error) {
	if runtime.GOOS != "linux" {
		return nil, errors.New("回放选片需要 Linux 和 procfs")
	}
	pos, err := s.read()
	if err != nil {
		return nil, err
	}
	path, root, err := s.resolve(pos)
	if err != nil {
		return nil, err
	}
	p, f, err := openPhoto(path)
	if err != nil {
		return nil, err
	}
	fdPath := fmt.Sprintf("/proc/self/fd/%d", f.Fd())
	if pin, err := os.Stat(fdPath); err != nil || !sameFileVersion(pin, p.info) {
		f.Close()
		return nil, errors.New("无法通过 procfs 核对回放文件")
	}
	if again, err := s.read(); err != nil || again != pos {
		f.Close()
		return nil, errPlayback
	}
	p.playback = &playbackSelection{s, pos, root, f}
	fmt.Fprintf(out, "回放选片 卡%d / %s\n", pos.slot, pos.relative)
	return []photo{p}, nil
}

// Preserve the original basename for Owly, but bind it to ExtraFiles[0]
// (child fd 3). Replacing the card path after confirmation cannot retarget it.
func (v *playbackSelection) backendPath(p photo) (string, error) {
	path, root, err := v.source.resolve(v.position)
	if err != nil || path != p.path || !os.SameFile(root, v.root) {
		return "", errPlayback
	}
	if info, err := os.Lstat(path); err != nil || !sameFileVersion(info, p.info) {
		return "", errPlayback
	}
	if pos, err := v.source.read(); err != nil || pos != v.position {
		return "", errPlayback
	}
	dir, err := os.MkdirTemp("", "nova-playback-")
	if err != nil {
		return "", err
	}
	link := filepath.Join(dir, filepath.Base(path))
	if err := os.Symlink("/proc/self/fd/3", link); err != nil {
		os.Remove(dir)
		return "", err
	}
	return link, nil
}
