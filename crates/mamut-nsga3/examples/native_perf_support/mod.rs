//! Example-only requested-allocation probe. Never linked into either library.
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicBool, AtomicIsize, AtomicU64, Ordering::Relaxed};

// Compile two binaries. In the timing binary this constant is false: all
// counter branches (including the ACTIVE load) are compiled out in release.
pub const ENABLED: bool = option_env!("PERF002_ALLOC_PROBE").is_some();
static ACTIVE: AtomicBool = AtomicBool::new(false);
static CALLS: AtomicU64 = AtomicU64::new(0);
static BYTES: AtomicU64 = AtomicU64::new(0);
static FREED: AtomicU64 = AtomicU64::new(0);
static LIVE: AtomicIsize = AtomicIsize::new(0);
static PEAK: AtomicIsize = AtomicIsize::new(0);

pub struct Probe;

fn allocated(bytes: usize) {
    CALLS.fetch_add(1, Relaxed);
    BYTES.fetch_add(bytes as u64, Relaxed);
    let live = LIVE.fetch_add(bytes as isize, Relaxed) + bytes as isize;
    PEAK.fetch_max(live, Relaxed);
}

fn freed(bytes: usize) {
    FREED.fetch_add(bytes as u64, Relaxed);
    LIVE.fetch_sub(bytes as isize, Relaxed);
}

// SAFETY: every call is forwarded once to System with the exact pointer,
// layout and size received, including null results. No pointer is inspected,
// retained, dereferenced, or allocated by the counters. Realloc failure leaves
// the old block and counters unchanged. Relaxed atomics cannot recursively
// allocate. This single-threaded executable toggles ACTIVE only outside calls.
// Library forbid(unsafe_code) is unchanged; this is an isolated executable.
unsafe impl GlobalAlloc for Probe {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        // SAFETY: caller provides GlobalAlloc's valid layout; forwarded intact.
        let ptr = unsafe { System.alloc(layout) };
        if ENABLED && ACTIVE.load(Relaxed) && !ptr.is_null() {
            allocated(layout.size());
        }
        ptr
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        // SAFETY: same forwarding invariant as alloc.
        let ptr = unsafe { System.alloc_zeroed(layout) };
        if ENABLED && ACTIVE.load(Relaxed) && !ptr.is_null() {
            allocated(layout.size());
        }
        ptr
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        if ENABLED && ACTIVE.load(Relaxed) {
            freed(layout.size());
        }
        // SAFETY: pointer and original layout are forwarded unchanged.
        unsafe { System.dealloc(ptr, layout) };
    }

    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, size: usize) -> *mut u8 {
        // SAFETY: original allocation and requested size are forwarded intact.
        let next = unsafe { System.realloc(ptr, layout, size) };
        if ENABLED && ACTIVE.load(Relaxed) && !next.is_null() {
            freed(layout.size());
            allocated(size);
        }
        next
    }
}

#[derive(Clone, Copy, Default)]
pub struct Counts {
    pub calls: u64,
    pub bytes: u64,
    pub freed: u64,
    pub peak_delta: isize,
}

pub fn begin() {
    if ENABLED {
        assert!(!ACTIVE.load(Relaxed), "nested allocation probe");
        CALLS.store(0, Relaxed);
        BYTES.store(0, Relaxed);
        FREED.store(0, Relaxed);
        LIVE.store(0, Relaxed);
        PEAK.store(0, Relaxed);
        ACTIVE.store(true, Relaxed);
    }
}

pub fn end() -> Counts {
    if !ENABLED {
        return Counts::default();
    }
    ACTIVE.store(false, Relaxed);
    Counts {
        calls: CALLS.load(Relaxed),
        bytes: BYTES.load(Relaxed),
        freed: FREED.load(Relaxed),
        peak_delta: PEAK.load(Relaxed),
    }
}
