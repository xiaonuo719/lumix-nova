package main

import (
	"bufio"
	"errors"
	"io"
	"reflect"
	"strings"
	"testing"
)

func presses(input string) controls {
	return controls{bufio.NewScanner(strings.NewReader(input)), true}
}

func TestKeysPhotos(t *testing.T) {
	list := []entry{{"a", "card1"}, {"b", "card2"}}
	for _, tc := range []struct {
		input string
		want  []string
	}{
		{"next\nup\nok\ndown\ndown\nok\nnext", []string{"a", "b"}},
		{"ok\nok\ndown\nok\nnext", []string{"b"}},
		{"ok\nback", nil}, {"ok", nil}, {"ok\nunknown\nnext", nil},
	} {
		got, err := presses(tc.input).photos(list, io.Discard)
		if !reflect.DeepEqual(got, tc.want) || (tc.want == nil && !errors.Is(err, errCancelled)) || (tc.want != nil && err != nil) {
			t.Fatalf("%q: %v %v", tc.input, got, err)
		}
	}
}

func TestKeysConfirm(t *testing.T) {
	devices, err := parse(strings.NewReader(peers), false)
	if err != nil {
		t.Fatal(err)
	}
	for _, end := range []string{"ok", "back", "down", "down\nup\nok", "YES", "down\nback", "down\nok"} {
		c := presses("down\nok\n" + end)
		r, err := c.destination(devices, io.Discard)
		if err != nil || r.ID != "cd34" {
			t.Fatal(r, err)
		}
		if c.confirm(io.Discard) != (end == "down\nok") {
			t.Fatal(end)
		}
	}
	if _, err := presses("back").destination(devices, io.Discard); !errors.Is(err, errCancelled) {
		t.Fatal(err)
	}
}
