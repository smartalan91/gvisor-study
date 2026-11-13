//go:build linux && (amd64 || arm64)

package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"runtime"
	"syscall"
)

type caseResult struct {
	Name   string `json:"name"`
	Passed bool   `json:"passed"`
	Detail string `json:"detail,omitempty"`
}

type report struct {
	Environment  string       `json:"environment"`
	Architecture string       `json:"architecture"`
	Expectation  string       `json:"expectation"`
	Status       string       `json:"status"`
	Cases        []caseResult `json:"cases"`
	Reason       string       `json:"reason,omitempty"`
}

func fatalPending(err error) {
	fmt.Fprintln(os.Stderr, "FAIL:", err, "(exiting with request memory still pinned)")
	os.Exit(1)
}

func main() {
	expect := flag.String("expect", "supported", "supported or enosys (original gVisor)")
	env := flag.String("environment", "unspecified", "label, e.g. native/runsc-baseline/runsc-patched")
	flag.Parse()
	if *expect != "supported" && *expect != "enosys" {
		fmt.Fprintln(os.Stderr, "invalid -expect")
		os.Exit(2)
	}
	out := report{Environment: *env, Architecture: runtime.GOARCH, Expectation: *expect, Status: "fail", Cases: []caseResult{}}
	exitCode := 1
	// Emit machine-readable evidence even on a setup skip.
	defer func() { json.NewEncoder(os.Stdout).Encode(out); os.Exit(exitCode) }()
	r, err := newRing()
	if err != nil {
		out.Reason = "io_uring_setup/mapping: " + err.Error()
		if errors.Is(err, syscall.ENOSYS) || errors.Is(err, syscall.EPERM) || errors.Is(err, syscall.EACCES) {
			out.Status = "skip"
			exitCode = 77
		}
		return
	}
	defer r.close()
	check := func(name string, err error) bool {
		c := caseResult{Name: name, Passed: err == nil}
		if err != nil {
			c.Detail = err.Error()
		}
		out.Cases = append(out.Cases, c)
		return err == nil
	}
	regCheck := func(name string, n int, e, wantErr syscall.Errno, wantN int) bool {
		if e != wantErr || (e == 0 && n != wantN) {
			return check(name, fmt.Errorf("return=(%d,%v), want=(%d,%v)", n, e, wantN, wantErr))
		}
		return check(name, nil)
	}
	readCheck := func(name string, fd int32, fixed bool, off uint64, want []byte, wantRes int32) bool {
		data, n, err := r.readv(fd, fixed, off, 16)
		if err == nil && n != wantRes {
			err = fmt.Errorf("CQE=%d, want %d", n, wantRes)
		}
		if err == nil && n > int32(len(data)) {
			err = fmt.Errorf("CQE length %d exceeds buffer length %d", n, len(data))
		}
		if err == nil && n > 0 && !bytes.Equal(data[:int(n)], want) {
			err = fmt.Errorf("data=%q, want %q", data[:int(n)], want)
		}
		return check(name, err)
	}
	dir, err := os.MkdirTemp("", "registered-files-")
	if err != nil {
		check("fixtures", err)
		return
	}
	defer os.RemoveAll(dir)
	create := func(name, contents string) (*os.File, error) {
		f, err := os.Create(dir + "/" + name)
		if err != nil {
			return nil, err
		}
		if _, err = f.WriteString(contents); err != nil {
			f.Close()
			return nil, err
		}
		return f, nil
	}
	a, err := create("a", "abcdefgh")
	if err != nil {
		check("file A", err)
		return
	}
	defer a.Close()
	b, err := create("b", "BBBBBBBB")
	if err != nil {
		check("file B", err)
		return
	}
	defer b.Close()
	c, err := create("c", "CCCCCCCC")
	if err != nil {
		check("file C", err)
		return
	}
	defer c.Close()
	afd, bfd, cfd := int32(a.Fd()), int32(b.Fd()), int32(c.Fd())
	if !readCheck("ordinary READV control", afd, false, 0, []byte("abcdefgh"), 8) {
		return
	}
	if *expect == "enosys" {
		n, e := r.files([]int32{afd})
		if regCheck("registered files absent", n, e, syscall.ENOSYS, 0) {
			out.Status = "pass"
			exitCode = 0
		}
		return
	}
	n, e := r.files([]int32{afd, -1, 1 << 30})
	if !regCheck("initial registration rejects invalid fd", n, e, syscall.EBADF, 0) {
		return
	}
	n, e = r.files([]int32{afd, bfd, cfd})
	if !regCheck("failed registration rolled back", n, e, 0, 0) {
		return
	}
	n, e = r.files([]int32{afd})
	regCheck("duplicate registration", n, e, syscall.EBUSY, 0)
	readCheck("fixed-file slot zero", 0, true, 0, []byte("abcdefgh"), 8)
	readCheck("explicit positive offset", 0, true, 3, []byte("defgh"), 5)
	readCheck("EOF", 0, true, 8, nil, 0)
	readCheck("out-of-range fixed index", 3, true, 0, nil, -int32(syscall.EBADF))
	readCheck("negative fixed index", -1, true, 0, nil, -int32(syscall.EBADF))
	// Force the original process FD to refer to C while the slot must retain A.
	if !check("close original descriptor", a.Close()) {
		return
	}
	if !check("reuse original descriptor", syscall.Dup3(int(cfd), int(afd), 0)) {
		return
	}
	defer syscall.Close(int(afd))
	readCheck("ordinary reused descriptor reads C", afd, false, 0, []byte("CCCCCCCC"), 8)
	readCheck("registered reference still reads A", 0, true, 0, []byte("abcdefgh"), 8)
	n, e = r.update(0, []int32{bfd, 1 << 30, cfd})
	regCheck("partial update returns completed prefix", n, e, 0, 1)
	readCheck("updated prefix reads B", 0, true, 0, []byte("BBBBBBBB"), 8)
	readCheck("failing replacement leaves hole", 1, true, 0, nil, -int32(syscall.EBADF))
	readCheck("unprocessed suffix still reads C", 2, true, 0, []byte("CCCCCCCC"), 8)
	n, e = r.update(0, []int32{skipFile, -1})
	regCheck("skip and remove count as processed", n, e, 0, 2)
	readCheck("skip preserves B", 0, true, 0, []byte("BBBBBBBB"), 8)
	n, e = r.update(0, []int32{1 << 30})
	regCheck("first replacement error", n, e, syscall.EBADF, 0)
	readCheck("first failing replacement also empties slot", 0, true, 0, nil, -int32(syscall.EBADF))
	n, e = r.register(unregisterFiles, nil, 0)
	regCheck("unregister", n, e, 0, 0)
	readCheck("fixed read after unregister", 2, true, 0, nil, -int32(syscall.EBADF))
	n, e = r.register(unregisterFiles, nil, 0)
	regCheck("second unregister", n, e, syscall.ENXIO, 0)
	n, e = r.files([]int32{-1, bfd})
	regCheck("sparse initial registration", n, e, 0, 0)
	readCheck("sparse hole", 0, true, 0, nil, -int32(syscall.EBADF))
	readCheck("sparse occupied slot", 1, true, 0, []byte("BBBBBBBB"), 8)
	n, e = r.register(unregisterFiles, nil, 0)
	regCheck("final unregister", n, e, 0, 0)
	for _, c := range out.Cases {
		if !c.Passed {
			return
		}
	}
	out.Status = "pass"
	exitCode = 0
}
