package main

import (
	"context"
	"flag"
	"fmt"
	"nova/sender/ble"
	"os"
	"os/signal"
	"syscall"
)

func main() {
	var c ble.Config
	flag.StringVar(&c.Port, "uart", "/dev/ttyUSI0", "dedicated H4 UART")
	flag.IntVar(&c.Version, "version", 3, "1 or 3")
	flag.IntVar(&c.Baud, "baud", 3000000, "115200 or 3000000")
	flag.BoolVar(&c.Flow, "flow", true, "RTS/CTS")
	flag.BoolVar(&c.IBS, "ibs", false, "QCA IBS")
	flag.BoolVar(&c.NonConnectable, "nonconn", false, "ADV_NONCONN_IND")
	dry := flag.Bool("dry-run", false, "print H4 frames without opening UART")
	flag.Parse()
	if *dry {
		fs, e := ble.Frames(c)
		if e != nil {
			fmt.Fprintln(os.Stderr, e)
			os.Exit(2)
		}
		for _, f := range fs {
			fmt.Printf("%x\n", f)
		}
		return
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM, syscall.SIGUSR1)
	defer stop()
	if e := ble.Run(ctx, c, nil, nil); e != nil {
		fmt.Fprintln(os.Stderr, e)
		os.Exit(1)
	}
}
