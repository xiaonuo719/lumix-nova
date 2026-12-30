package main

import (
	"fmt"
	"io"
)

// Only fixed event names and integer percentages cross the overlay boundary.
type statusOutput struct {
	io.Writer
	stream io.Writer
}

func emit(out io.Writer, event string) {
	if target, ok := out.(statusOutput); ok {
		fmt.Fprintln(target.stream, event)
	}
}
