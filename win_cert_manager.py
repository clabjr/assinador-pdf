import ctypes
import ctypes.wintypes
import hashlib

from asn1crypto import algos as asn1_algos
from asn1crypto import x509 as asn1_x509
from pyhanko.sign import signers


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_ncrypt = ctypes.WinDLL("ncrypt", use_last_error=True)


CERT_NCRYPT_KEY_SPEC = 0xFFFFFFFF
CRYPT_ACQUIRE_ALLOW_NCRYPT_KEY = 0x00010000
CRYPT_ACQUIRE_PREFER_NCRYPT_KEY = 0x00020000
BCRYPT_PAD_PKCS1 = 2
CERT_STORE_CLOSE_FORCE_FLAG = 0x00000001


_CALG = {
    "sha1": 0x00008004,
    "sha256": 0x0000800C,
    "sha384": 0x0000800D,
    "sha512": 0x0000800E,
}


_CNG_ALG = {
    "sha1": "SHA1",
    "sha256": "SHA256",
    "sha384": "SHA384",
    "sha512": "SHA512",
}


class _BCRYPT_PKCS1_PADDING_INFO(ctypes.Structure):
    _fields_ = [("pszAlgId", ctypes.c_wchar_p)]


_crypt32.CertOpenSystemStoreW.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.wintypes.LPCWSTR,
]
_crypt32.CertOpenSystemStoreW.restype = ctypes.wintypes.HANDLE

_crypt32.CertEnumCertificatesInStore.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.c_void_p,
]
_crypt32.CertEnumCertificatesInStore.restype = ctypes.c_void_p

_crypt32.CertCloseStore.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.wintypes.DWORD,
]
_crypt32.CertCloseStore.restype = ctypes.wintypes.BOOL

_crypt32.CryptAcquireCertificatePrivateKey.argtypes = [
    ctypes.c_void_p,
    ctypes.wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.wintypes.HANDLE),
    ctypes.POINTER(ctypes.wintypes.DWORD),
    ctypes.POINTER(ctypes.wintypes.BOOL),
]
_crypt32.CryptAcquireCertificatePrivateKey.restype = ctypes.wintypes.BOOL

_advapi32.CryptCreateHash.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.wintypes.UINT,
    ctypes.wintypes.HANDLE,
    ctypes.wintypes.DWORD,
    ctypes.POINTER(ctypes.wintypes.HANDLE),
]
_advapi32.CryptCreateHash.restype = ctypes.wintypes.BOOL

_advapi32.CryptHashData.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.c_char_p,
    ctypes.wintypes.DWORD,
    ctypes.wintypes.DWORD,
]
_advapi32.CryptHashData.restype = ctypes.wintypes.BOOL

_advapi32.CryptSignHashW.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.wintypes.DWORD,
    ctypes.c_wchar_p,
    ctypes.wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.wintypes.DWORD),
]
_advapi32.CryptSignHashW.restype = ctypes.wintypes.BOOL

_advapi32.CryptDestroyHash.argtypes = [ctypes.wintypes.HANDLE]
_advapi32.CryptDestroyHash.restype = ctypes.wintypes.BOOL

_advapi32.CryptReleaseContext.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.wintypes.DWORD,
]
_advapi32.CryptReleaseContext.restype = ctypes.wintypes.BOOL

_ncrypt.NCryptSignHash.argtypes = [
    ctypes.wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_char_p,
    ctypes.wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.wintypes.DWORD,
    ctypes.POINTER(ctypes.wintypes.DWORD),
    ctypes.wintypes.DWORD,
]
_ncrypt.NCryptSignHash.restype = ctypes.c_long

_ncrypt.NCryptFreeObject.argtypes = [ctypes.wintypes.HANDLE]
_ncrypt.NCryptFreeObject.restype = ctypes.c_long


class _CERT_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("dwCertEncodingType", ctypes.wintypes.DWORD),
        ("pbCertEncoded", ctypes.POINTER(ctypes.c_ubyte)),
        ("cbCertEncoded", ctypes.wintypes.DWORD),
        ("pCertInfo", ctypes.c_void_p),
        ("hCertStore", ctypes.wintypes.HANDLE),
    ]


def _erro_windows():
    return ctypes.get_last_error()


def _erro_windows_hex():
    erro = _erro_windows()
    return f"0x{erro & 0xFFFFFFFF:08X}"


def _abrir_store_pessoal():
    store = _crypt32.CertOpenSystemStoreW(0, "MY")

    if not store:
        raise RuntimeError(
            f"Nao foi possivel abrir o repositorio Pessoal do Windows. Erro Windows: {_erro_windows()}"
        )

    return store


def certificados_do_repositorio(nome_repositorio):
    """
    Certificados (DER) de um repositorio do usuario no Windows, por exemplo
    "ROOT" (autoridades raiz confiaveis) ou "CA" (intermediarias).
    """
    store = _crypt32.CertOpenSystemStoreW(0, nome_repositorio)
    if not store:
        return []

    certificados = []
    contexto = None
    try:
        while True:
            contexto = _crypt32.CertEnumCertificatesInStore(store, contexto)
            if not contexto:
                break
            certificados.append(_der_do_contexto(contexto))
    finally:
        _crypt32.CertCloseStore(store, CERT_STORE_CLOSE_FORCE_FLAG)
    return certificados


def _der_do_contexto(cert_ctx_handle):
    contexto = ctypes.cast(
        cert_ctx_handle,
        ctypes.POINTER(_CERT_CONTEXT)
    ).contents

    return ctypes.string_at(
        contexto.pbCertEncoded,
        contexto.cbCertEncoded
    )


def _thumbprint(der):
    return hashlib.sha1(der).hexdigest().upper()


def _nome_certificado(cert):
    subject = cert.subject.native

    return (
        subject.get("common_name")
        or subject.get("organization_name")
        or cert.subject.human_friendly
        or "(sem nome)"
    )


def _serial_certificado(cert):
    return f"{cert.serial_number:X}"


def _emitido_por(cert):
    issuer = cert.issuer.native

    return (
        issuer.get("common_name")
        or issuer.get("organization_name")
        or cert.issuer.human_friendly
        or ""
    )


def _data_certificado(cert, campo):
    valor = cert["tbs_certificate"]["validity"][campo].native
    return valor.strftime("%d/%m/%Y") if valor else ""


def _enumerar_contextos():
    store = _abrir_store_pessoal()
    contexto = None

    try:
        while True:
            contexto = _crypt32.CertEnumCertificatesInStore(
                store,
                contexto
            )

            if not contexto:
                break

            yield contexto
    finally:
        _crypt32.CertCloseStore(
            store,
            CERT_STORE_CLOSE_FORCE_FLAG
        )


def listar_certificados_windows():
    resultados = []

    for contexto in _enumerar_contextos():
        der = _der_do_contexto(contexto)
        cert = asn1_x509.Certificate.load(der)

        resultados.append({
            "label": _nome_certificado(cert),
            "issuer": _emitido_por(cert),
            "serial": _serial_certificado(cert),
            "thumbprint": _thumbprint(der),
            "not_before": _data_certificado(cert, "not_before"),
            "not_after": _data_certificado(cert, "not_after"),
            "der": der,
        })

    return resultados


def _capi_sign(h_prov, key_spec, data, digest_alg):
    calg = _CALG.get(digest_alg, _CALG["sha256"])
    h_hash = ctypes.wintypes.HANDLE()

    if not _advapi32.CryptCreateHash(h_prov, calg, 0, 0, ctypes.byref(h_hash)):
        if _erro_windows_hex() == "0x80090008":
            raise RuntimeError(
                "O certificado foi aberto por um provedor CryptoAPI antigo que nao "
                "aceita o algoritmo SHA256. Reimporte o certificado A1 no Windows "
                "usando um provedor moderno, como 'Microsoft Enhanced RSA and AES "
                "Cryptographic Provider', ou selecione outro certificado."
            )

        raise RuntimeError(f"CryptCreateHash falhou. Erro Windows: {_erro_windows_hex()}")

    try:
        if not _advapi32.CryptHashData(h_hash, data, len(data), 0):
            raise RuntimeError(f"CryptHashData falhou. Erro Windows: {_erro_windows()}")

        sig_len = ctypes.wintypes.DWORD(0)
        _advapi32.CryptSignHashW(h_hash, key_spec, None, 0, None, ctypes.byref(sig_len))

        sig_buf = (ctypes.c_ubyte * sig_len.value)()
        if not _advapi32.CryptSignHashW(h_hash, key_spec, None, 0, sig_buf, ctypes.byref(sig_len)):
            raise RuntimeError(f"CryptSignHash falhou. Erro Windows: {_erro_windows()}")

        return bytes(sig_buf[:sig_len.value])[::-1]
    finally:
        _advapi32.CryptDestroyHash(h_hash)


def _cng_sign(h_key, data, digest_alg, ecdsa=False):
    alg_name = _CNG_ALG.get(digest_alg, "SHA256")
    digest = hashlib.new(digest_alg, data).digest()

    if ecdsa:
        # ECDSA nao usa padding; o CNG devolve r||s (formato IEEE P1363).
        padding_ptr = None
        flags = 0
    else:
        padding_info = _BCRYPT_PKCS1_PADDING_INFO(alg_name)
        padding_ptr = ctypes.byref(padding_info)
        flags = BCRYPT_PAD_PKCS1

    sig_len = ctypes.wintypes.DWORD(0)
    status = _ncrypt.NCryptSignHash(
        h_key,
        padding_ptr,
        digest,
        len(digest),
        None,
        0,
        ctypes.byref(sig_len),
        flags,
    )

    if status != 0:
        raise RuntimeError(f"NCryptSignHash falhou: 0x{status & 0xFFFFFFFF:08x}")

    sig_buf = ctypes.create_string_buffer(sig_len.value)
    status = _ncrypt.NCryptSignHash(
        h_key,
        padding_ptr,
        digest,
        len(digest),
        sig_buf,
        sig_len.value,
        ctypes.byref(sig_len),
        flags,
    )

    if status != 0:
        raise RuntimeError(f"NCryptSignHash falhou: 0x{status & 0xFFFFFFFF:08x}")

    assinatura = bytes(sig_buf.raw[:sig_len.value])

    if ecdsa:
        # CMS exige a assinatura ECDSA codificada em DER (SEQUENCE r, s).
        return asn1_algos.DSASignature.from_p1363(assinatura).dump()

    return assinatura


def _sign_with_context(cert_ctx_handle, data, digest_alg, ecdsa=False):
    h_prov = ctypes.wintypes.HANDLE()
    key_spec = ctypes.wintypes.DWORD()
    caller_free = ctypes.wintypes.BOOL()

    ok = _crypt32.CryptAcquireCertificatePrivateKey(
        cert_ctx_handle,
        CRYPT_ACQUIRE_ALLOW_NCRYPT_KEY | CRYPT_ACQUIRE_PREFER_NCRYPT_KEY,
        None,
        ctypes.byref(h_prov),
        ctypes.byref(key_spec),
        ctypes.byref(caller_free),
    )

    if not ok:
        raise RuntimeError(
            "Nao foi possivel acessar a chave privada do certificado selecionado. "
            f"Erro Windows: {_erro_windows()}"
        )

    try:
        if key_spec.value == CERT_NCRYPT_KEY_SPEC:
            return _cng_sign(h_prov.value, data, digest_alg, ecdsa=ecdsa)

        if ecdsa:
            raise RuntimeError(
                "A chave ECDSA deste certificado foi aberta por um provedor "
                "CryptoAPI antigo, que nao suporta ECDSA."
            )

        return _capi_sign(h_prov.value, key_spec.value, data, digest_alg)
    finally:
        if caller_free:
            if key_spec.value == CERT_NCRYPT_KEY_SPEC:
                _ncrypt.NCryptFreeObject(h_prov)
            else:
                _advapi32.CryptReleaseContext(h_prov, 0)


def _buscar_der_por_thumbprint(cert_thumbprint):
    cert_thumbprint = cert_thumbprint.upper()

    for contexto in _enumerar_contextos():
        der = _der_do_contexto(contexto)

        if _thumbprint(der) == cert_thumbprint:
            return der

    return None


def criar_signer_windows(cert_thumbprint):
    der = _buscar_der_por_thumbprint(cert_thumbprint)

    if der is None:
        raise RuntimeError(
            "Certificado nao encontrado no repositorio Pessoal do Windows "
            f"(thumbprint: {cert_thumbprint})"
        )

    return WindowsStoreSigner(der, cert_thumbprint)


class WindowsStoreSigner(signers.Signer):
    def __init__(self, cert_der, cert_thumbprint):
        signing_cert = asn1_x509.Certificate.load(cert_der)
        super().__init__(signing_cert=signing_cert)
        self.cert_thumbprint = cert_thumbprint.upper()
        self.ecdsa = signing_cert.public_key.algorithm == "ec"
        tamanho_chave = (signing_cert.public_key.bit_size + 7) // 8
        # Tamanho maximo da assinatura, para reservar espaco no PDF.
        self._tamanho_assinatura = (
            2 * tamanho_chave + 9 if self.ecdsa else tamanho_chave
        )

    async def async_sign_raw(self, data, digest_algorithm, dry_run=False):
        if dry_run:
            # Usado so para estimar o espaco reservado no PDF.
            return b"\x00" * self._tamanho_assinatura

        for contexto in _enumerar_contextos():
            der = _der_do_contexto(contexto)

            if _thumbprint(der) == self.cert_thumbprint:
                return _sign_with_context(
                    contexto,
                    data,
                    digest_algorithm.lower(),
                    ecdsa=self.ecdsa,
                )

        raise RuntimeError(
            "Certificado nao encontrado no repositorio Pessoal do Windows "
            f"(thumbprint: {self.cert_thumbprint})"
        )
