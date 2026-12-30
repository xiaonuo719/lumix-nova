//go:build !linux

package ble

import "errors"

func openPort(Config) (port, error) { return nil, errors.New("UART requires Linux") }
