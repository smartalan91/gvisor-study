package main

import (
	"testing"
	"unsafe"
)

// Wrong ABI offsets silently corrupt shared rings; cross-compilation alone
// does not detect that class of harness bug.
func TestLinuxUAPILayouts(t *testing.T) {
	checks := []struct {
		name      string
		got, want uintptr
	}{
		{"offsets size", unsafe.Sizeof(ringOffsets{}), 40},
		{"CQ offsets size", unsafe.Sizeof(completionOffsets{}), 40},
		{"CQ entries offset", unsafe.Offsetof(completionOffsets{}.CQEs), 20},
		{"params size", unsafe.Sizeof(ringParams{}), 120},
		{"params SQ", unsafe.Offsetof(ringParams{}.SQ), 40},
		{"params CQ", unsafe.Offsetof(ringParams{}.CQ), 80},
		{"SQE size", unsafe.Sizeof(submission{}), 64},
		{"SQE fd", unsafe.Offsetof(submission{}.FD), 4},
		{"SQE offset", unsafe.Offsetof(submission{}.Offset), 8},
		{"SQE address", unsafe.Offsetof(submission{}.Address), 16},
		{"SQE data", unsafe.Offsetof(submission{}.UserData), 32},
		{"CQE size", unsafe.Sizeof(completion{}), 16},
		{"update size", unsafe.Sizeof(fileUpdate{}), 16},
		{"update pointer", unsafe.Offsetof(fileUpdate{}.FDs), 8},
	}
	for _, c := range checks {
		if c.got != c.want {
			t.Errorf("%s: got %d, want %d", c.name, c.got, c.want)
		}
	}
}

func TestMappingBounds(t *testing.T) {
	for _, c := range []struct {
		size                 int
		offset, count, width uint32
		want                 bool
	}{
		{64, 0, 1, 64, true}, {64, 1, 1, 64, false},
		{128, 64, 4, 16, true}, {127, 64, 4, 16, false},
		{4096, 0xfffffff0, 16, 64, false},
		{4096, 0, 0xffffffff, 64, false},
	} {
		if got := spanFits(c.size, c.offset, c.count, c.width); got != c.want {
			t.Errorf("%+v: got %v", c, got)
		}
	}
}
