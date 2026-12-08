package main

import "testing"

func TestTrainingShot(t *testing.T) {
	for _, tc := range []struct{ base, armor, want int }{{7, 2, 5}, {4, 4, 1}, {3, 8, 1}} {
		if got := ShotDamage(tc.base, tc.armor); got != tc.want {
			t.Errorf("ShotDamage(%d,%d)=%d, want %d", tc.base, tc.armor, got, tc.want)
		}
	}
}
