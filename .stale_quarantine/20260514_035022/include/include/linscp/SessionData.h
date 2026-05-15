#pragma once

#include "linscp/Compat.h"
#include "linscp/Option.h"

namespace linscp {

enum TCipher { cipWarn, cip3DES, cipBlowfish, cipAES, cipDES, cipArcfour, cipChaCha20, cipAESGCM, cipCount };
constexpr int CIPHER_COUNT = cipCount;

enum TFSProtocol { fsSCPonly = 0, fsSFTP = 1, fsSFTPonly = 2, fsFTP = 5, fsWebDAV = 6, fsS3 = 7 };
constexpr int FSPROTOCOL_COUNT = fsS3 + 1;

enum TProxyMethod { pmNone, pmSocks4, pmSocks5, pmHTTP, pmTelnet, pmCmd };
enum TKex { kexWarn, kexDHGroup1, kexDHGroup14, kexDHGroup15, kexDHGroup16, kexDHGroup17, kexDHGroup18, kexDHGEx, kexRSA, kexECDH, kexNTRUHybrid, kexMLKEM25519Hybrid, kexMLKEMNISTHybrid, kexCount };
constexpr int KEX_COUNT = kexCount;
enum THostKey { hkWarn, hkRSA, hkDSA, hkECDSA, hkED25519, hkED448, hkCount };
constexpr int HOSTKEY_COUNT = hkCount;
enum TGssLib { gssGssApi32, gssSspi, gssCustom };
constexpr int GSSLIB_COUNT = gssCustom + 1;
enum TPingType { ptOff, ptNullPacket, ptDummyCommand };
enum TFtpPingType { fptOff, fptDummyCommand0, fptDummyCommand, fptDirectoryListing };
enum TAddressFamily { afAuto, afIPv4, afIPv6 };
enum TFtps { ftpsNone, ftpsImplicit, ftpsExplicitSsl, ftpsExplicitTls };
enum TTlsVersion { ssl2 = 2, ssl3 = 3, tls10 = 10, tls11 = 11, tls12 = 12, tls13 = 13, tlsMin = tls10, tlsDefaultMin = tls12, tlsMax = tls13 };
enum TS3UrlStyle { s3usVirtualHost, s3usPath };
enum TSessionSource { ssNone, ssStored, ssStoredModified };

constexpr int SFTPMaxVersionAuto = -1;

enum TSessionUrlFlags {
  sufSpecific = 0x01, sufUserName = 0x02, sufPassword = 0x04, sufHostKey = 0x08,
  sufRawSettings = 0x10, sufHttpForWebDAV = 0x20,
  sufSession = sufUserName | sufPassword | sufHostKey,
  sufComplete = sufSession | sufRawSettings,
  sufOpen = sufUserName | sufPassword
};

enum TParseUrlFlags {
  pufAllowStoredSiteWithProtocol = 0x01, pufUnsafe = 0x02,
  pufPreferProtocol = 0x04, pufParseOnly = 0x08
};

extern const UnicodeString CipherNames[CIPHER_COUNT];
extern const UnicodeString KexNames[KEX_COUNT];
extern const UnicodeString HostKeyNames[HOSTKEY_COUNT];
extern const UnicodeString GssLibNames[GSSLIB_COUNT];
extern const wchar_t FSProtocolNames[FSPROTOCOL_COUNT][16];
extern const int DefaultSendBuf;
extern const UnicodeString AnonymousUserName;
extern const UnicodeString AnonymousPassword;
extern const int SshPortNumber;
extern const int FtpPortNumber;
extern const int FtpsImplicitPortNumber;
extern const int HTTPPortNumber;
extern const int HTTPSPortNumber;
extern const int TelnetPortNumber;
extern const int ProxyPortNumber;
extern const UnicodeString SshProtocol;
extern const UnicodeString TelnetProtocol;
extern const UnicodeString SftpProtocol;
extern const UnicodeString ScpProtocol;
extern const UnicodeString FtpProtocol;
extern const UnicodeString FtpsProtocol;
extern const UnicodeString FtpesProtocol;
extern const UnicodeString WebDAVProtocol;
extern const UnicodeString WebDAVSProtocol;
extern const UnicodeString S3Protocol;
extern const UnicodeString LinSCPProtocolPrefix;
extern const wchar_t UrlParamSeparator;
extern const wchar_t UrlParamValueSeparator;
extern const UnicodeString UrlHostKeyParamName;
extern const UnicodeString UrlSaveParamName;
extern const UnicodeString PassphraseOption;
extern const UnicodeString RawSettingsOption;

TDateTime SecToDateTime(int seconds);
bool IsSshProtocol(TFSProtocol protocol);
bool IsTlsProtocol(TFSProtocol protocol, TFtps ftps = ftpsExplicitTls);
int DefaultPortForProtocol(TFSProtocol protocol, TFtps ftps = ftpsExplicitTls, bool secureWebDav = true);
UnicodeString ProtocolUrlName(TFSProtocol protocol, TFtps ftps = ftpsExplicitTls, bool secureWebDav = true);
TFSProtocol ProtocolFromUrlName(const UnicodeString &protocol);
UnicodeString NormalizeHostName(const UnicodeString &host);

class TSessionData : public TObject {
public:
  TSessionData();

  UnicodeString Name;
  UnicodeString HostName;
  UnicodeString RemoteDirectory;
  int PortNumber;
  UnicodeString UserName;
  UnicodeString Password;
  UnicodeString PrivateKeyFile;
  UnicodeString HostKey;
  UnicodeString SshHostKeyPolicy;
  UnicodeString KnownHostsFile;
  UnicodeString S3Region;
  UnicodeString S3Endpoint;
  TFSProtocol FSProtocol;
  TFtps Ftps;
  bool SecureWebDAV;
  TProxyMethod ProxyMethod;
  UnicodeString ProxyHost;
  int ProxyPort;

  void Assign(const TSessionData &other);
  void SetProtocol(TFSProtocol protocol);
  UnicodeString ProtocolName() const;
  UnicodeString SessionUrl(int flags = sufOpen) const;
  bool ParseUrl(const UnicodeString &url, int flags = 0);
  bool IsSameSite(const TSessionData &other) const;
  bool HasPassword() const;
  bool HasPrivateKey() const;
  int DefaultPort() const;
};

} // namespace linscp
