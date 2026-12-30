package main

import (
	"encoding/json"
	"errors"
	"io"
	"path/filepath"
)

// capture associates files in a single DCIM album. This input never opens
// files: it only references the first scan of the selected card directories.
type capture struct {
	Card   int    `json:"card"`
	Photo  string `json:"photo"`
	Past   string `json:"past"`
	Future string `json:"future"`
}
type pairRecord struct{ photo, past, future *media }

func (a *album) readLedger(r io.Reader) error {
	invalid := errors.New("invalid or ambiguous capture ledger")
	limit := &io.LimitedReader{R: r, N: 65537}
	dec := json.NewDecoder(limit)
	dec.DisallowUnknownFields()
	var rows []capture
	if dec.Decode(&rows) != nil || dec.Decode(new(any)) != io.EOF || limit.N == 0 || len(rows) == 0 || len(rows) > 32 {
		return invalid
	}
	used := map[*media]bool{}
	var records []pairRecord
	for _, row := range rows {
		if row.Card < 1 || row.Card > len(a.roots) || row.Past == "" && row.Future == "" {
			return invalid
		}
		root := a.roots[row.Card-1]
		lookup := func(rel string, video bool) *media {
			if rel == "" || !filepath.IsLocal(rel) || filepath.Clean(rel) != rel || filepath.Dir(rel) != filepath.Dir(row.Photo) {
				return nil
			}
			key := mediaKey(row.Card, filepath.Join(root, rel))
			m := a.previous[key]
			if m == nil || m.video != video || used[m] || video && m.Size > 400000000 {
				return nil
			}
			used[m] = true
			return m
		}
		rec := pairRecord{lookup(row.Photo, false), lookup(row.Past, true), lookup(row.Future, true)}
		if rec.photo == nil || row.Past != "" && rec.past == nil || row.Future != "" && rec.future == nil {
			return invalid
		}
		records = append(records, rec)
	}
	a.records = records
	return nil
}

// Never reattach a prior record to a replacement file or a partial group.
func (a *album) ledgerEntries() []map[string]int {
	entries := []map[string]int{}
	for _, rec := range a.records {
		row := map[string]int{}
		for field, initial := range map[string]*media{"p": rec.photo, "pv": rec.past, "fv": rec.future} {
			if initial == nil {
				continue
			}
			cur := a.previous[initial.key]
			if cur == nil || cur.id == 0 || !same(initial, cur.info) {
				row = nil
				break
			}
			row[field] = cur.id
		}
		if row != nil {
			entries = append(entries, row)
		}
	}
	return entries
}
