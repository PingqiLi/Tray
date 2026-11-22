// Tests DERP protocol forwarding with synthetic keys and certificate pinning.
// It never reads real Tailscale private keys or sends application traffic.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"time"

	"tailscale.com/derp"
	"tailscale.com/derp/derphttp"
	"tailscale.com/net/netmon"
	"tailscale.com/tailcfg"
	"tailscale.com/types/key"
)

type fixtureKeys struct{ A, B key.NodePrivate }

func main() {
	keyFile := flag.String("keys", "", "private synthetic-key file")
	mapFile := flag.String("map", "", "fixture DERPRegion JSON")
	generate := flag.Bool("generate", false, "create synthetic keys and print only public keys")
	denyOnly := flag.Bool("deny-only", false, "verify pinned TLS and rejection of an unapproved synthetic key")
	flag.Parse()
	if *keyFile == "" && !*denyOnly {
		panic("missing fixture key path")
	}
	var keys fixtureKeys
	if *generate {
		keys = fixtureKeys{key.NewNode(), key.NewNode()}
		data, _ := json.Marshal(keys)
		f, err := os.OpenFile(*keyFile, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if err != nil {
			panic(err)
		}
		if _, err = f.Write(data); err != nil {
			panic(err)
		}
		f.Close()
		json.NewEncoder(os.Stdout).Encode(map[string]any{"A": keys.A.Public(), "B": keys.B.Public()})
		return
	}
	if !*denyOnly {
		data, err := os.ReadFile(*keyFile)
		if err != nil {
			panic(err)
		}
		if err = json.Unmarshal(data, &keys); err != nil {
			panic(err)
		}
	}
	data, err := os.ReadFile(*mapFile)
	if err != nil {
		panic(err)
	}
	var region tailcfg.DERPRegion
	if err = json.Unmarshal(data, &region); err != nil {
		panic(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	makeClient := func(k key.NodePrivate) *derphttp.Client {
		c := derphttp.NewRegionClient(k, func(string, ...any) {}, netmon.NewStatic(), func() *tailcfg.DERPRegion { return &region })
		c.BaseContext = func() context.Context { return ctx }
		return c
	}
	if *denyOnly {
		client := makeClient(key.NewNode())
		defer client.Close()
		deadline := time.AfterFunc(15*time.Second, func() { client.Close() })
		defer deadline.Stop()
		_, closer, _, err := client.DialRegionTLS(ctx, &region)
		if err != nil {
			panic(err)
		}
		closer.Close()
		if err = client.Connect(ctx); err == nil {
			_, err = client.Recv()
		}
		if err == nil {
			panic("production relay accepted an unapproved synthetic key")
		}
		json.NewEncoder(os.Stdout).Encode(map[string]any{"certificatePinVerified": true, "unauthorizedKeyRejected": true})
		return
	}
	a, b, denied := makeClient(keys.A), makeClient(keys.B), makeClient(key.NewNode())
	defer a.Close()
	defer b.Close()
	defer denied.Close()
	deadline := time.AfterFunc(20*time.Second, func() { a.Close(); b.Close(); denied.Close() })
	defer deadline.Stop()
	if err = a.Connect(ctx); err != nil {
		panic(err)
	}
	if err = b.Connect(ctx); err != nil {
		panic(err)
	}
	for _, client := range []*derphttp.Client{a, b} {
		for {
			message, err := client.Recv()
			if err != nil {
				panic(err)
			}
			if _, ok := message.(derp.ServerInfoMessage); ok {
				break
			}
		}
	}
	go func() {
		for {
			message, err := b.Recv()
			if err != nil {
				return
			}
			if packet, ok := message.(derp.ReceivedPacket); ok {
				if packet.Source != keys.A.Public() {
					continue
				}
				if err := b.Send(keys.A.Public(), bytes.Clone(packet.Data)); err != nil {
					return
				}
			}
		}
	}()
	var samples []float64
	for i := 0; i < 5; i++ {
		payload := []byte(fmt.Sprintf("tray-synthetic-relay-probe-%d", i))
		start := time.Now()
		if err = a.Send(keys.B.Public(), payload); err != nil {
			panic(err)
		}
		for {
			message, err := a.Recv()
			if err != nil {
				panic(err)
			}
			if packet, ok := message.(derp.ReceivedPacket); ok {
				if packet.Source != keys.B.Public() || !bytes.Equal(packet.Data, payload) {
					panic("fixture payload mismatch")
				}
				break
			}
		}
		samples = append(samples, float64(time.Since(start).Microseconds())/1000)
	}
	unauthorizedRejected := false
	if err = denied.Connect(ctx); err != nil {
		unauthorizedRejected = true
	} else {
		_, err = denied.Recv()
		unauthorizedRejected = err != nil
	}
	if !unauthorizedRejected {
		panic("unapproved synthetic key was accepted")
	}
	json.NewEncoder(os.Stdout).Encode(map[string]any{"certificatePinVerified": true, "roundTripMilliseconds": samples,
		"payloadIntegrityVerified": true, "unauthorizedKeyRejected": unauthorizedRejected})
}
