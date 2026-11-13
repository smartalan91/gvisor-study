package main

// Linux UAPI layouts for io_uring on little-endian Linux amd64 and arm64.
// These declarations avoid a liburing/cgo dependency in the baseline fixture.
type ringOffsets struct {
	Head, Tail, Mask, Entries, Flags, Dropped, Array, Reserved uint32
	UserAddr                                                   uint64
}

type completionOffsets struct {
	Head, Tail, Mask, Entries, Overflow, CQEs, Flags, Reserved uint32
	UserAddr                                                   uint64
}

type ringParams struct {
	SQEntries, CQEntries, Flags, SQThreadCPU, SQThreadIdle uint32
	Features, WorkqueueFD                                  uint32
	Reserved                                               [3]uint32
	SQ                                                     ringOffsets
	CQ                                                     completionOffsets
}

type submission struct {
	Opcode, Flags            uint8
	Priority                 uint16
	FD                       int32
	Offset, Address          uint64
	Length, RWFlags          uint32
	UserData                 uint64
	BufferIndex, Personality uint16
	SpliceFD                 int32
	Address3, Padding        uint64
}

type completion struct {
	UserData uint64
	Result   int32
	Flags    uint32
}

type fileUpdate struct {
	Offset, Reserved uint32
	FDs              uint64
}

const (
	opReadv               = 1
	fixedFile             = 1
	registerFiles         = 2
	unregisterFiles       = 3
	updateFiles           = 6
	skipFile        int32 = -2
)

// spanFits avoids wrapping user-supplied offsets when inspecting ring mappings.
func spanFits(size int, offset, count, width uint32) bool {
	return uint64(offset)+uint64(count)*uint64(width) <= uint64(size)
}
