//! Small Win32 boundary. Ownership of the output buffer stays here.

use std::io;
use std::ptr::{null, null_mut};
use std::slice;

use windows_sys::Win32::Foundation::LocalFree;
use windows_sys::Win32::Security::Cryptography::{
    CRYPT_INTEGER_BLOB, CRYPTPROTECT_UI_FORBIDDEN, CryptProtectData, CryptUnprotectData,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{MB_ICONERROR, MessageBoxW};
use zeroize::{Zeroize, Zeroizing};

struct DpapiBuffer(CRYPT_INTEGER_BLOB);

impl DpapiBuffer {
    fn bytes(&self) -> &[u8] {
        if self.0.pbData.is_null() {
            return &[];
        }
        // SAFETY: DPAPI allocated this buffer and set its length. This slice borrows it.
        unsafe { slice::from_raw_parts(self.0.pbData, self.0.cbData as usize) }
    }
}

impl Drop for DpapiBuffer {
    fn drop(&mut self) {
        if !self.0.pbData.is_null() {
            // SAFETY: This instance owns the DPAPI allocation. No borrowed slice survives Drop.
            unsafe {
                slice::from_raw_parts_mut(self.0.pbData, self.0.cbData as usize).zeroize();
                LocalFree(self.0.pbData.cast());
            }
        }
    }
}

fn transform(bytes: &[u8], unprotect: bool) -> io::Result<DpapiBuffer> {
    let len = u32::try_from(bytes.len()).map_err(io::Error::other)?;
    let input = CRYPT_INTEGER_BLOB {
        cbData: len,
        // DATA_BLOB uses a mutable pointer even when the API only reads the input.
        pbData: bytes.as_ptr().cast_mut(),
    };
    let mut output = DpapiBuffer(CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: null_mut(),
    });
    // SAFETY: input lives through the call; optional pointers are null as documented.
    // With no machine-scope flag, Windows binds the secret to the current user.
    let ok = unsafe {
        if unprotect {
            CryptUnprotectData(
                &input,
                null_mut(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut output.0,
            )
        } else {
            CryptProtectData(
                &input,
                null(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut output.0,
            )
        }
    };
    if ok == 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(output)
}

pub fn protect(bytes: &[u8]) -> io::Result<Vec<u8>> {
    Ok(transform(bytes, false)?.bytes().to_vec())
}

pub fn unprotect(bytes: &[u8]) -> io::Result<Zeroizing<Vec<u8>>> {
    Ok(Zeroizing::new(transform(bytes, true)?.bytes().to_vec()))
}

pub fn show_startup_error(message: &str) {
    let title: Vec<u16> = "BetterUltron".encode_utf16().chain([0]).collect();
    let text: Vec<u16> = message.encode_utf16().chain([0]).collect();
    // SAFETY: both UTF-16 buffers are nul-terminated and live through the Win32 call.
    unsafe { MessageBoxW(null_mut(), text.as_ptr(), title.as_ptr(), MB_ICONERROR) };
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dpapi_round_trip_uses_real_windows() {
        let data = b"test-only dummy credential";
        let encrypted = protect(data).unwrap();
        assert!(!encrypted.windows(data.len()).any(|window| window == data));
        assert_eq!(unprotect(&encrypted).unwrap().as_slice(), data);
    }
}
