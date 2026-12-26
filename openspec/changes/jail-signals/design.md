# Design

## Context

procd starts a jailed service through ujail, whose process it watches and signals. ujail clones a child, which sets up the jail and becomes the service's program, and the two agree on each step over pipes: the child says it is there, ujail answers. ujail passes the signals it gets on to the child.

## Goals / Non-Goals

**Goals:**
- A service whose jail is being set up when a signal comes runs afterwards, whichever service it is.

**Non-Goals:**
- A signal between the program's start and its own handlers, whose default ends the program: procd starts it again, as it does any service that ends.

## Decisions

### D1. The fault is ujail's, and is fixed there

A signal interrupts ujail's `read()` of the child's first word, the one read of the handshakes that does not try again. ujail then waits for the child to exit, and the child for ujail's answer. The patch reads it as the others are read.

The init script could be kept from signalling a service that has just started, as OpenWrt's does within one reload. That would mend dnsmasq alone, and two reloads in a row tell nothing of each other.

### D2. The test signals while the jail is set up

The test restarts dnsmasq and sends it one signal after another, several times over, and waits until it listens where it did. A single signal would meet the moment only now and then. On emulated boards the set-up takes long enough for a series to.

### D3. The bus's first word is read through a signal

A program takes its signals, then connects to ubus, where libubus reads ubusd's hello in a `read()` that does not try again. A signal in that moment ends the program: ujail before the jail exists, dnsmasq before it listens. procd starts the service again after 5 s, so the LAN is without DHCP and DNS that long, and a busy ubusd makes the moment long.

The patch (openwrt 0084) reads the hello again in libubus, for every program that connects. ujail could connect before it takes signals, but the signal would then end it by its default action, and dnsmasq would be as before.

The test holds ubusd still while a jail starts, signals the jail and lets ubusd go on: the moment is met every time.

## Risks / Trade-offs

- [The test's signals can end dnsmasq before it handles them] → procd starts it again after 5 s, and the test waits for that.
