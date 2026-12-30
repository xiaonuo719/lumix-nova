package main

import (
	"bytes"
	"image"
	"image/jpeg"
	"net/http/httptest"
	"testing"
)

func TestSingleFile(t *testing.T) {
	var b bytes.Buffer
	if e := jpeg.Encode(&b, image.NewGray(image.Rect(0, 0, 640, 480)), nil); e != nil {
		t.Fatal(e)
	}
	g, e := selected(bytes.NewReader(b.Bytes()), int64(b.Len()))
	if e != nil {
		t.Fatal(e)
	}
	for _, tc := range []struct {
		method, query, span string
		code                int
	}{
		{"GET", item, "bytes=511-", 206}, {"HEAD", item, "", 200}, {"POST", item, "", 405}, {"GET", "../other", "", 404}, {"GET", item + "&p=other", "", 404}, {"GET", item, "bytes=9999999-", 416}, {"GET", item, "bytes=0-2,5-8", 416},
	} {
		req := httptest.NewRequest(tc.method, "/api/file?p="+tc.query, nil)
		if tc.span != "" {
			req.Header.Set("Range", tc.span)
		}
		w := httptest.NewRecorder()
		g.ServeHTTP(w, req)
		if w.Code != tc.code {
			t.Fatalf("%+v got %d", tc, w.Code)
		}
		if tc.code == 206 && !bytes.Equal(w.Body.Bytes(), b.Bytes()[511:]) {
			t.Fatal("range mismatch")
		}
		if tc.method == "HEAD" && w.Body.Len() != 0 {
			t.Fatal("HEAD returned body")
		}
	}
}
func TestRejectNonJPEG(t *testing.T) {
	if _, e := selected(bytes.NewReader([]byte("data")), 4); e == nil {
		t.Fatal("invalid JPEG accepted")
	}
}
