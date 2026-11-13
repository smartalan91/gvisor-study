//go:build linux && (amd64 || arm64)

package main

import (
	"fmt"
	"runtime"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"
)

// These syscall numbers are shared by Linux amd64 and arm64.
const sysSetup, sysEnter, sysRegister = 425, 426, 427

type ring struct {
	fd           int
	p            ringParams
	sq, cq, sqes []byte
	shared       bool
	sequence     uint64
}

func newRing() (*ring, error) {
	r := &ring{fd: -1}
	fd, _, errno := syscall.Syscall(sysSetup, 8, uintptr(unsafe.Pointer(&r.p)), 0)
	if errno != 0 {
		return nil, errno
	}
	r.fd = int(fd)
	sqSize := int(r.p.SQ.Array) + int(r.p.SQEntries)*4
	cqSize := int(r.p.CQ.CQEs) + int(r.p.CQEntries)*16
	r.shared = r.p.Features&1 != 0
	if r.shared && cqSize > sqSize {
		sqSize = cqSize
	}
	var err error
	r.sq, err = syscall.Mmap(r.fd, 0, sqSize, syscall.PROT_READ|syscall.PROT_WRITE, syscall.MAP_SHARED)
	if err != nil {
		r.close()
		return nil, err
	}
	if r.shared {
		r.cq = r.sq
	} else {
		r.cq, err = syscall.Mmap(r.fd, 0x8000000, cqSize, syscall.PROT_READ|syscall.PROT_WRITE, syscall.MAP_SHARED)
		if err != nil {
			r.close()
			return nil, err
		}
	}
	r.sqes, err = syscall.Mmap(r.fd, 0x10000000, int(r.p.SQEntries)*64, syscall.PROT_READ|syscall.PROT_WRITE, syscall.MAP_SHARED)
	if err != nil {
		r.close()
		return nil, err
	}
	if err = r.validate(); err != nil {
		r.close()
		return nil, err
	}
	return r, nil
}

func (r *ring) validate() error {
	for _, side := range []struct {
		b                                   []byte
		head, tail, mask, entries, n, width uint32
	}{
		{r.sq, r.p.SQ.Head, r.p.SQ.Tail, r.p.SQ.Mask, r.p.SQ.Array, r.p.SQEntries, 4},
		{r.cq, r.p.CQ.Head, r.p.CQ.Tail, r.p.CQ.Mask, r.p.CQ.CQEs, r.p.CQEntries, 16},
	} {
		for _, off := range []uint32{side.head, side.tail, side.mask} {
			if off%4 != 0 || !spanFits(len(side.b), off, 1, 4) {
				return fmt.Errorf("invalid ring control offset %d", off)
			}
		}
		if side.entries%4 != 0 || !spanFits(len(side.b), side.entries, side.n, side.width) {
			return fmt.Errorf("invalid ring entry mapping")
		}
	}
	if r.p.SQEntries == 0 || r.p.CQEntries == 0 ||
		r.p.SQEntries&(r.p.SQEntries-1) != 0 || r.p.CQEntries&(r.p.CQEntries-1) != 0 ||
		atomic.LoadUint32(word(r.sq, r.p.SQ.Mask)) != r.p.SQEntries-1 ||
		atomic.LoadUint32(word(r.cq, r.p.CQ.Mask)) != r.p.CQEntries-1 {
		return fmt.Errorf("invalid ring dimensions")
	}
	return nil
}

func (r *ring) close() {
	if r.fd >= 0 {
		syscall.Close(r.fd)
		r.fd = -1
	}
	if len(r.sqes) > 0 {
		syscall.Munmap(r.sqes)
	}
	if len(r.cq) > 0 && !r.shared {
		syscall.Munmap(r.cq)
	}
	if len(r.sq) > 0 {
		syscall.Munmap(r.sq)
	}
}

func word(b []byte, off uint32) *uint32 { return (*uint32)(unsafe.Pointer(&b[int(off)])) }

func (r *ring) register(op uint32, ptr unsafe.Pointer, count uint32) (int, syscall.Errno) {
	n, _, errno := syscall.Syscall6(sysRegister, uintptr(r.fd), uintptr(op), uintptr(ptr), uintptr(count), 0, 0)
	runtime.KeepAlive(ptr)
	if errno != 0 {
		return -1, errno
	}
	return int(n), 0
}

func (r *ring) files(fds []int32) (int, syscall.Errno) {
	if len(fds) == 0 {
		return r.register(registerFiles, nil, 0)
	}
	n, e := r.register(registerFiles, unsafe.Pointer(&fds[0]), uint32(len(fds)))
	runtime.KeepAlive(fds)
	return n, e
}

func (r *ring) update(offset uint32, fds []int32) (int, syscall.Errno) {
	u := fileUpdate{Offset: offset}
	if len(fds) > 0 {
		var pin runtime.Pinner
		pin.Pin(&fds[0])
		defer pin.Unpin()
		u.FDs = uint64(uintptr(unsafe.Pointer(&fds[0])))
	}
	n, e := r.register(updateFiles, unsafe.Pointer(&u), uint32(len(fds)))
	runtime.KeepAlive(fds)
	return n, e
}

func (r *ring) readv(fd int32, fixed bool, offset uint64, length int) ([]byte, int32, error) {
	data := make([]byte, length)
	iov := syscall.Iovec{Base: &data[0], Len: uint64(length)}
	// Native io_uring may retain these pointers after enter returns.
	var pin runtime.Pinner
	pin.Pin(&data[0])
	pin.Pin(&iov)
	tail := atomic.LoadUint32(word(r.sq, r.p.SQ.Tail))
	index := tail & (r.p.SQEntries - 1)
	r.sequence++
	sqe := submission{Opcode: opReadv, FD: fd, Offset: offset, Address: uint64(uintptr(unsafe.Pointer(&iov))), Length: 1, UserData: r.sequence}
	if fixed {
		sqe.Flags = fixedFile
	}
	*(*submission)(unsafe.Pointer(&r.sqes[int(index)*64])) = sqe
	atomic.StoreUint32(word(r.sq, r.p.SQ.Array+index*4), index)
	atomic.StoreUint32(word(r.sq, r.p.SQ.Tail), tail+1)
	n, _, errno := syscall.Syscall6(sysEnter, uintptr(r.fd), 1, 0, 0, 0, 0)
	// On ambiguous submission failures, leave buffers pinned until process exit.
	// Unpinning before the kernel finishes would turn a test failure into UAF.
	if errno != 0 || n != 1 {
		fatalPending(fmt.Errorf("enter submitted %d: %v", n, errno))
	}
	deadline := time.Now().Add(5 * time.Second)
	for {
		head := atomic.LoadUint32(word(r.cq, r.p.CQ.Head))
		if head != atomic.LoadUint32(word(r.cq, r.p.CQ.Tail)) {
			idx := head & (r.p.CQEntries - 1)
			cqe := *(*completion)(unsafe.Pointer(&r.cq[int(r.p.CQ.CQEs)+int(idx)*16]))
			atomic.StoreUint32(word(r.cq, r.p.CQ.Head), head+1)
			if cqe.UserData != r.sequence {
				fatalPending(fmt.Errorf("unexpected CQE identity %d", cqe.UserData))
			}
			pin.Unpin()
			return data, cqe.Result, nil
		}
		if time.Now().After(deadline) {
			fatalPending(fmt.Errorf("completion timeout; no zero-submission wait used"))
		}
		time.Sleep(time.Millisecond)
	}
}
