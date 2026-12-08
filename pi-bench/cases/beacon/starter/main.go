package main

import (
	"encoding/json"
	"fmt"
	"os"
)

// ShotDamage is also used by the original single-shot training level.
func ShotDamage(base, armor int) int {
	if base <= armor {
		return 1
	}
	return base - armor
}

func main() {
	var shot struct {
		Base  int `json:"base"`
		Armor int `json:"armor"`
	}
	if err := json.NewDecoder(os.Stdin).Decode(&shot); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if err := json.NewEncoder(os.Stdout).Encode(map[string]int{"damage": ShotDamage(shot.Base, shot.Armor)}); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
