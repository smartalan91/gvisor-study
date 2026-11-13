//go:build !linux || (!amd64 && !arm64)

package main

import (
	"fmt"
	"os"
)

func main() {
	fmt.Fprintln(os.Stderr, "SKIP: execution requires Linux amd64 or arm64; no kernel conformance cases executed")
	os.Exit(77)
}
