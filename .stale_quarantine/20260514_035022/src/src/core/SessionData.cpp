// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/SessionData.h"

#include <cwctype>
#include <sstream>

namespace linscp {

const UnicodeString CipherNames[CIPHER_COUNT] = {L"WARN", L"3des", L"blowfish", L"aes", L"des", L"arcfour", L"chacha20", L"aesgcm"};
const UnicodeString KexNames[KEX_COUNT] = {L"WARN", L"dh-group1-sha1", L"dh-group14-sha1", L"dh-group15-sha512", L"dh-group16-sha512", L"dh-group17-sha512", L"dh-group18-sha512", L"dh-gex-sha1", L"rsa", L"ecdh", L"ntru-curve25519", L"mlkem-curve25519", L"mlkem-nist"};
const UnicodeString HostKeyNames[HOSTKEY_COUNT] = {L"WARN", L"rsa", L"dsa", L"ecdsa", L"ed25519", L"ed448"};
const UnicodeString GssLibNames[GSSLIB_COUNT] = {L"gssapi32", L"sspi", L"custom"};
const wchar_t FSProtocolNames[FSPROTOCOL_COUNT][16] = { L"SCP", L"SFTP (SCP)", L"SFTP", L"", L"", L"FTP", L"WebDAV", L"S3" };
const int SshPortNumber = 22;
const int FtpPortNumber = 21;
const int FtpsImplicitPortNumber = 990;
const int HTTPPortNumber = 80;
const int HTTPSPortNumber = 443;
const int TelnetPortNumber = 23;
const int DefaultSendBuf = 262144;
const int ProxyPortNumber = 80;
const UnicodeString AnonymousUserName(L"anonymous");
const UnicodeString AnonymousPassword(L"anonymous@example.com");
const UnicodeString SshProtocol(L"ssh");
const UnicodeString TelnetProtocol(L"telnet");
const UnicodeString SftpProtocol(L"sftp");
const UnicodeString ScpProtocol(L"scp");
const UnicodeString FtpProtocol(L"ftp");
const UnicodeString FtpsProtocol(L"ftps");
const UnicodeString FtpesProtocol(L"ftpes");
const UnicodeString WebDAVProtocol(L"dav");
const UnicodeString WebDAVSProtocol(L"davs");
const UnicodeString S3Protocol(L"s3");
const UnicodeString LinSCPProtocolPrefix(L"linscp-");
const wchar_t UrlParamSeparator = L';';
const wchar_t UrlParamValueSeparator = L'=';
const UnicodeString UrlHostKeyParamName(L"fingerprint");
const UnicodeString UrlSaveParamName(L"save");
const UnicodeString PassphraseOption(L"passphrase");
const UnicodeString RawSettingsOption(L"rawsettings");

TDateTime SecToDateTime(int seconds) { return static_cast<TDateTime>(seconds) / 86400.0; }

bool IsSshProtocol(TFSProtocol protocol) {
  return protocol == fsSCPonly || protocol == fsSFTP || protocol == fsSFTPonly;
}

bool IsTlsProtocol(TFSProtocol protocol, TFtps ftps) {
  return (protocol == fsFTP && ftps != ftpsNone) || protocol == fsWebDAV;
}

int DefaultPortForProtocol(TFSProtocol protocol, TFtps ftps, bool secureWebDav) {
  switch (protocol) {
  case fsSCPonly:
  case fsSFTP:
  case fsSFTPonly:
    return SshPortNumber;
  case fsFTP:
    return ftps == ftpsImplicit ? FtpsImplicitPortNumber : FtpPortNumber;
  case fsWebDAV:
    return secureWebDav ? HTTPSPortNumber : HTTPPortNumber;
  case fsS3:
    return HTTPSPortNumber;
  default:
    return SshPortNumber;
  }
}

UnicodeString ProtocolUrlName(TFSProtocol protocol, TFtps ftps, bool secureWebDav) {
  switch (protocol) {
  case fsSCPonly:
    return ScpProtocol;
  case fsSFTP:
  case fsSFTPonly:
    return SftpProtocol;
  case fsFTP:
    if (ftps == ftpsImplicit) return FtpsProtocol;
    if (ftps == ftpsExplicitSsl || ftps == ftpsExplicitTls) return FtpesProtocol;
    return FtpProtocol;
  case fsWebDAV:
    return secureWebDav ? WebDAVSProtocol : WebDAVProtocol;
  case fsS3:
    return S3Protocol;
  default:
    return SftpProtocol;
  }
}

TFSProtocol ProtocolFromUrlName(const UnicodeString &protocol) {
  const UnicodeString p = protocol.LowerCase();
  if (p == ScpProtocol) return fsSCPonly;
  if (p == SftpProtocol || p == SshProtocol) return fsSFTP;
  if (p == FtpProtocol || p == FtpsProtocol || p == FtpesProtocol) return fsFTP;
  if (p == WebDAVProtocol || p == WebDAVSProtocol) return fsWebDAV;
  if (p == S3Protocol) return fsS3;
  return fsSFTP;
}

UnicodeString NormalizeHostName(const UnicodeString &host) { return host.Trim().LowerCase(); }

TSessionData::TSessionData()
    : PortNumber(SshPortNumber), SshHostKeyPolicy(L"accept-new"), FSProtocol(fsSFTP), Ftps(ftpsNone), SecureWebDAV(true),
      ProxyMethod(pmNone), ProxyPort(ProxyPortNumber) {}

void TSessionData::Assign(const TSessionData &other) { *this = other; }

void TSessionData::SetProtocol(TFSProtocol protocol) {
  FSProtocol = protocol;
  PortNumber = DefaultPort();
}

UnicodeString TSessionData::ProtocolName() const { return ProtocolUrlName(FSProtocol, Ftps, SecureWebDAV); }

bool TSessionData::HasPassword() const { return !Password.IsEmpty(); }
bool TSessionData::HasPrivateKey() const { return !PrivateKeyFile.IsEmpty(); }
int TSessionData::DefaultPort() const { return DefaultPortForProtocol(FSProtocol, Ftps, SecureWebDAV); }

UnicodeString TSessionData::SessionUrl(int flags) const {
  UnicodeString out = ProtocolName() + L"://";
  if ((flags & sufUserName) && !UserName.IsEmpty()) {
    out += UserName;
    if ((flags & sufPassword) && !Password.IsEmpty()) {
      out += L":";
      out += Password;
    }
    out += L"@";
  }
  out += HostName;
  if (PortNumber != DefaultPort()) {
    out += L":";
    out += IntToStr(PortNumber);
  }
  if ((flags & sufHostKey) && !HostKey.IsEmpty()) {
    out += L";";
    out += UrlHostKeyParamName;
    out += L"=";
    out += HostKey;
  }
  if (!RemoteDirectory.IsEmpty() && RemoteDirectory != L"/") {
    out += RemoteDirectory;
  }
  return out;
}

bool TSessionData::ParseUrl(const UnicodeString &url, int flags) {
  DebugUsedParam(flags);
  UnicodeString work = url.Trim();
  UnicodeString protocol = CutToChar(work, L':', false).LowerCase();
  if (work.Pos(L"//") == 1) {
    work.Delete(1, 2);
  }

  Name = UnicodeString();
  HostName = UnicodeString();
  RemoteDirectory = UnicodeString(L"/");
  UserName = UnicodeString();
  Password = UnicodeString();
  PrivateKeyFile = UnicodeString();
  HostKey = UnicodeString();
  SshHostKeyPolicy = UnicodeString(L"accept-new");
  KnownHostsFile = UnicodeString();
  S3Region = UnicodeString();
  S3Endpoint = UnicodeString();
  ProxyMethod = pmNone;
  ProxyHost = UnicodeString();
  ProxyPort = ProxyPortNumber;

  FSProtocol = ProtocolFromUrlName(protocol);
  Ftps = protocol == FtpsProtocol ? ftpsImplicit : (protocol == FtpesProtocol ? ftpsExplicitTls : ftpsNone);
  SecureWebDAV = protocol == WebDAVSProtocol || protocol == S3Protocol;

  UnicodeString hostAndParams = CutToChar(work, L'/', false);
  RemoteDirectory = work.IsEmpty() ? UnicodeString(L"/") : (UnicodeString(L"/") + work);
  UnicodeString authority = CutToChar(hostAndParams, UrlParamSeparator, false);
  UnicodeString params = hostAndParams;
  UnicodeString userInfo = authority;
  int at = authority.Pos(L'@');
  if (at > 0) {
    userInfo = authority.SubString(1, at - 1);
    authority = authority.SubString(at + 1, authority.Length());
    UnicodeString user = CutToChar(userInfo, L':', false);
    UserName = user;
    Password = userInfo;
  }
  UnicodeString portPart = authority;
  HostName = CutToChar(portPart, L':', false);
  PortNumber = portPart.IsEmpty() ? DefaultPort() : StrToIntDef(portPart, DefaultPort());

  while (!params.IsEmpty()) {
    UnicodeString pair = CutToChar(params, UrlParamSeparator, false);
    UnicodeString key = CutToChar(pair, UrlParamValueSeparator, false).LowerCase();
    const UnicodeString value = pair;
    if (key == UrlHostKeyParamName || key == L"hostkey") {
      HostKey = value;
    } else if (key == L"identity" || key == L"privatekey" || key == L"keyfile") {
      PrivateKeyFile = value;
    } else if (key == L"hostkeypolicy" || key == L"host-key-policy" || key == L"stricthostkeychecking") {
      SshHostKeyPolicy = value;
    } else if (key == L"knownhosts" || key == L"known-hosts" || key == L"known_hosts") {
      KnownHostsFile = value;
    } else if (key == L"region" || key == L"s3region" || key == L"s3-region" || key == L"aws-region") {
      S3Region = value;
    } else if (key == L"endpoint" || key == L"s3endpoint" || key == L"s3-endpoint") {
      S3Endpoint = value;
    }
  }

  return !HostName.IsEmpty();
}

bool TSessionData::IsSameSite(const TSessionData &other) const {
  return FSProtocol == other.FSProtocol && PortNumber == other.PortNumber &&
         NormalizeHostName(HostName) == NormalizeHostName(other.HostName) && UserName == other.UserName;
}

} // namespace linscp
