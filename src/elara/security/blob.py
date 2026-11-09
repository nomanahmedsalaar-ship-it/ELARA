"""
Versioned encrypted blob format for ELARA SecurityEngine.

Format: [MAGIC:4][VERSION:1][NONCE:12][CIPHERTEXT:N][TAG:16]
- MAGIC: b'ELRA' (identifies ELARA blobs)
- VERSION: 1 byte (1 = current AES-GCM format)
- NONCE: 12 bytes (random per encryption)
- CIPHERTEXT: variable length
- TAG: 16 bytes (GCM auth tag)

All blobs are encrypted with AES-256-GCM using a data encryption key (DEK)
derived from the master key via HKDF-SHA256.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes


MAGIC = b"ELRA"
MAGIC_LEN = 4
VERSION_LEN = 1
NONCE_LEN = 12
TAG_LEN = 16
HEADER_LEN = MAGIC_LEN + VERSION_LEN + NONCE_LEN  # 17 bytes


class BlobVersion(IntEnum):
    """Supported blob format versions."""
    V1_AES256_GCM = 1


class BlobFormat:
    """Handles serialization/deserialization of versioned encrypted blobs."""
    
    @staticmethod
    def pack(version: BlobVersion, nonce: bytes, ciphertext: bytes, tag: bytes) -> bytes:
        """Pack components into wire format."""
        if len(nonce) != NONCE_LEN:
            raise ValueError(f"Nonce must be {NONCE_LEN} bytes, got {len(nonce)}")
        if len(tag) != TAG_LEN:
            raise ValueError(f"Tag must be {TAG_LEN} bytes, got {len(tag)}")
        if version not in BlobVersion:
            raise ValueError(f"Unsupported version: {version}")
        
        header = MAGIC + bytes([version]) + nonce
        return header + ciphertext + tag
    
    @staticmethod
    def unpack(data: bytes) -> tuple[BlobVersion, bytes, bytes, bytes]:
        """
        Unpack wire format into components.
        
        Returns: (version, nonce, ciphertext, tag)
        Raises: ValueError if format is invalid
        """
        if len(data) < HEADER_LEN + TAG_LEN:
            raise ValueError(f"Blob too short: {len(data)} bytes (min {HEADER_LEN + TAG_LEN})")
        
        magic = data[:MAGIC_LEN]
        if magic != MAGIC:
            raise ValueError(f"Invalid magic: {magic!r}, expected {MAGIC!r}")
        
        version_byte = data[MAGIC_LEN]
        try:
            version = BlobVersion(version_byte)
        except ValueError:
            raise ValueError(f"Unsupported blob version: {version_byte}")
        
        nonce = data[MAGIC_LEN + VERSION_LEN : MAGIC_LEN + VERSION_LEN + NONCE_LEN]
        ciphertext = data[HEADER_LEN : -TAG_LEN]
        tag = data[-TAG_LEN:]
        
        return version, nonce, ciphertext, tag


@dataclass(frozen=True)
class EncryptedBlob:
    """Immutable encrypted blob with version metadata."""
    version: BlobVersion
    nonce: bytes
    ciphertext: bytes
    tag: bytes
    
    def to_bytes(self) -> bytes:
        """Serialize to wire format."""
        return BlobFormat.pack(self.version, self.nonce, self.ciphertext, self.tag)
    
    @classmethod
    def from_bytes(cls, data: bytes) -> EncryptedBlob:
        """Deserialize from wire format."""
        version, nonce, ciphertext, tag = BlobFormat.unpack(data)
        return cls(version=version, nonce=nonce, ciphertext=ciphertext, tag=tag)
    
    @property
    def total_size(self) -> int:
        """Total serialized size in bytes."""
        return HEADER_LEN + len(self.ciphertext) + TAG_LEN


class CryptoEngine:
    """
    Core cryptographic operations using AES-256-GCM with HKDF-SHA256 key derivation.
    
    Key hierarchy:
    - Master Key (MK): 32 bytes, stored in OS keyring (or encrypted file fallback)
    - Data Encryption Key (DEK): derived per-blob via HKDF(master_key, salt=nonce, info=b"elara-dek")
    - Each blob gets unique nonce (12 bytes random) -> unique DEK -> unique encryption
    """
    
    HKDF_INFO = b"elara-dek"
    HKDF_SALT_LEN = 16  # Additional salt mixed with nonce for HKDF
    
    def __init__(self, master_key: bytes):
        """
        Initialize with master key.
        
        Args:
            master_key: 32-byte master key (from keyring or derived)
        """
        if len(master_key) != 32:
            raise ValueError(f"Master key must be 32 bytes, got {len(master_key)}")
        self._master_key = master_key
    
    def _derive_dek(self, nonce: bytes) -> bytes:
        """Derive data encryption key from master key + nonce."""
        # Use nonce as salt for HKDF (nonce is unique per encryption)
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=nonce,
            info=self.HKDF_INFO,
        )
        return hkdf.derive(self._master_key)
    
    def encrypt(self, plaintext: bytes, aad: bytes = b"") -> EncryptedBlob:
        """
        Encrypt plaintext with AES-256-GCM.
        
        Args:
            plaintext: Data to encrypt
            aad: Additional authenticated data (not encrypted, but authenticated)
            
        Returns:
            EncryptedBlob with version, nonce, ciphertext, tag
        """
        nonce = os.urandom(NONCE_LEN)
        dek = self._derive_dek(nonce)
        aesgcm = AESGCM(dek)
        ciphertext = aesgcm.encrypt(nonce, plaintext, aad)
        # ciphertext includes auth tag at the end (16 bytes)
        tag = ciphertext[-TAG_LEN:]
        ciphertext = ciphertext[:-TAG_LEN]
        return EncryptedBlob(
            version=BlobVersion.V1_AES256_GCM,
            nonce=nonce,
            ciphertext=ciphertext,
            tag=tag,
        )
    
    def decrypt(self, blob: EncryptedBlob, aad: bytes = b"") -> bytes:
        """
        Decrypt an encrypted blob.
        
        Args:
            blob: EncryptedBlob to decrypt
            aad: Additional authenticated data (must match encryption)
            
        Returns:
            Decrypted plaintext
            
        Raises:
            ValueError: If blob version unsupported or decryption fails
        """
        if blob.version != BlobVersion.V1_AES256_GCM:
            raise ValueError(f"Unsupported blob version: {blob.version}")
        
        dek = self._derive_dek(blob.nonce)
        aesgcm = AESGCM(dek)
        # Reconstruct ciphertext+tag for AESGCM
        ciphertext_with_tag = blob.ciphertext + blob.tag
        return aesgcm.decrypt(blob.nonce, ciphertext_with_tag, aad)
    
    def rotate_key(self, old_blob: EncryptedBlob, new_master_key: bytes, aad: bytes = b"") -> EncryptedBlob:
        """
        Re-encrypt a blob with a new master key (key rotation).
        
        Args:
            old_blob: Blob encrypted with old master key
            new_master_key: New 32-byte master key
            aad: Additional authenticated data
            
        Returns:
            New EncryptedBlob encrypted with new master key
        """
        plaintext = self.decrypt(old_blob, aad)
        new_engine = CryptoEngine(new_master_key)
        return new_engine.encrypt(plaintext, aad)