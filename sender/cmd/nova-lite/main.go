// nova-lite serves a selected JPEG or explicitly supplied DCIM roots on loopback.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"image"
	"image/jpeg"
	"io"
	"net"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"
)

const item = "DCIM/100NOVA/P1000001.JPG"

type gallery struct {
	source io.ReaderAt
	size   int64
	thumb  []byte
}

func selected(r io.ReaderAt, size int64) (gallery, error) {
	var g gallery
	if size <= 0 || size > 64<<20 {
		return g, errors.New("invalid JPEG size")
	}
	reader := func() io.Reader { return io.NewSectionReader(r, 0, size) }
	cfg, e := jpeg.DecodeConfig(reader())
	if e != nil || cfg.Width < 1 || cfg.Height < 1 || int64(cfg.Width)*int64(cfg.Height) > 26000000 {
		return g, errors.New("expected a JPEG of at most 26 MP")
	}
	img, e := jpeg.Decode(reader())
	if e != nil {
		return g, e
	}
	scale := (max(cfg.Width, cfg.Height) + 319) / 320
	small := image.NewRGBA(image.Rect(0, 0, max(1, cfg.Width/scale), max(1, cfg.Height/scale)))
	for y := 0; y < small.Bounds().Dy(); y++ {
		for x := 0; x < small.Bounds().Dx(); x++ {
			small.Set(x, y, img.At(x*scale, y*scale))
		}
	}
	var b bytes.Buffer
	if e = jpeg.Encode(&b, small, nil); e != nil {
		return g, e
	}
	return gallery{r, size, b.Bytes()}, nil
}
func (g gallery) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	if r.Method != "GET" && r.Method != "HEAD" {
		w.WriteHeader(405)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	switch r.URL.Path {
	case "/api/ping":
		io.WriteString(w, `{"ok":true,"mode":"single-jpeg"}`)
	case "/api/list":
		json.NewEncoder(w).Encode(map[string]any{"ok": true, "busy": false, "dir_errs": 0, "files": []any{map[string]any{"n": "P1000001.JPG", "p": item, "s": g.size, "t": 0}}})
	case "/api/file", "/api/thumb":
		q, ok := r.URL.Query()["p"]
		if !ok || len(q) != 1 || q[0] != item {
			w.WriteHeader(404)
			return
		}
		w.Header().Set("Content-Type", "image/jpeg")
		if r.URL.Path == "/api/thumb" {
			http.ServeContent(w, r, "preview.jpg", time.Time{}, bytes.NewReader(g.thumb))
			return
		}
		if len(r.Header.Values("Range")) > 1 || bytes.ContainsAny([]byte(r.Header.Get("Range")), ",") {
			w.WriteHeader(416)
			return
		}
		http.ServeContent(w, r, "image.jpg", time.Time{}, io.NewSectionReader(g.source, 0, g.size))
	default:
		w.WriteHeader(404)
	}
}
func run() error {
	test := flag.Bool("self-test", false, "synthetic in-memory JPEG and loopback HTTP, then exit")
	port := flag.Int("port", 8989, "loopback TCP port (0 for auto)")
	dcim := flag.Bool("dcim", false, "one or two DCIM directories on loopback")
	pairs := flag.Bool("pair-stems", false, "pair unique same-folder JPEG and movie stems")
	ledger := flag.Bool("ledger", false, "read explicit capture groups from stdin before serving DCIM")
	flag.Parse()
	if *test && *dcim || (*pairs || *ledger) && !*dcim || *pairs && *ledger {
		return errors.New("invalid mode combination")
	}
	if (*test && flag.NArg() != 0) || (!*test && !*dcim && flag.NArg() != 1) {
		return errors.New("use -self-test or select one JPEG")
	}
	var g gallery
	var err error
	var albumHandler *album
	if *dcim {
		albumHandler, err = newAlbum(flag.Args(), *pairs)
		if err == nil && *ledger {
			err = albumHandler.readLedger(os.Stdin)
		}
		if err == nil {
			time.Sleep(time.Second)
			err = albumHandler.refresh()
		}
	} else if *test {
		var b bytes.Buffer
		if err = jpeg.Encode(&b, image.NewGray(image.Rect(0, 0, 640, 480)), nil); err != nil {
			return err
		}
		g, err = selected(bytes.NewReader(b.Bytes()), int64(b.Len()))
	} else {
		f, e := os.OpenFile(flag.Arg(0), os.O_RDONLY|syscall.O_NONBLOCK|syscall.O_NOFOLLOW, 0)
		if e != nil {
			return errors.New("cannot open selection")
		}
		defer f.Close()
		st, e := f.Stat()
		if e != nil || !st.Mode().IsRegular() {
			return errors.New("regular file required")
		}
		g, err = selected(f, st.Size())
	}
	if err != nil {
		return err
	}
	listener, err := net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", *port))
	if err != nil {
		return err
	}
	server := http.Server{Handler: g, ReadTimeout: 5 * time.Second, WriteTimeout: 30 * time.Second, IdleTimeout: 10 * time.Second, MaxHeaderBytes: 8192}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if albumHandler != nil {
		server.Handler = albumHandler
		go albumHandler.watch(ctx)
	}
	done := make(chan error, 1)
	go func() { done <- server.Serve(listener) }()
	defer server.Close()
	base := "http://" + listener.Addr().String()
	if *test {
		client := http.Client{Timeout: 5 * time.Second}
		for _, path := range []string{"/api/ping", "/api/list", "/api/thumb?p=" + item, "/api/file?p=" + item} {
			resp, e := client.Get(base + path)
			if e != nil {
				return e
			}
			n, e := io.Copy(io.Discard, resp.Body)
			resp.Body.Close()
			if e != nil || resp.StatusCode != 200 || n < 1 || (path == "/api/file?p="+item && n != g.size) {
				return errors.New("loopback check failed")
			}
		}
		fmt.Println("NOVA_LITE_SELFTEST_PASS")
	} else {
		fmt.Println(base)
		select {
		case <-ctx.Done():
		case <-time.After(2 * time.Minute):
		case e := <-done:
			return e
		}
	}
	return server.Close()
}
func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
