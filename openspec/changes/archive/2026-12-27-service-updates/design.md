# Design

## Context

An init script hands procd a service's instances whole, at a start as at a reload. procd compares each with the one it holds, restarts those that changed and leaves the others alone. An instance that ends is started again after a while, until it has ended more often than its retries allow with no long run in between; procd then gives it up.

## Goals / Non-Goals

**Goals:**
- A service runs with what its init script last said, however little that changed.
- A service that is started again is started as a new one is.

**Non-Goals:**
- Other limits for the services: five crashes within an hour still end a service that keeps crashing.

## Decisions

### D1. The comparison is mended where it is

`blobmsg_list_equal()` serves the environment, the limits, the jail's mounts, the network devices and the data. It takes the data's length and compares from the header on; `blob_attr_equal()`, which the command is compared with, compares the whole attribute. The patch uses it.

An init script could be made to restart its service instead of reloading it. That would end what runs unchanged, and every init script would have to.

### D2. The count goes with what is asked for

The crashes of an instance count from nothing once procd is asked to start it, or to run it with another configuration. A reload that changes nothing leaves the count of a running instance, so that a service that crashes again and again is still given up when something reloads it in between.

### D3. The tests bring a service of their own

Each test gives procd a service of its own over ubus, as `procd.sh` does, and takes it away at the end: one that runs with a variable, which the test changes in its last character, and one that ends at once, which procd has to try as often after a second start as after the first.

## Risks / Trade-offs

- [A change that went unnoticed now restarts its service] → The init script asked for it. Every other change restarted it already, the same value one character longer among them.
