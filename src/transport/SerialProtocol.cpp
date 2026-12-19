#include "SerialProtocol.h"
#include <stdlib.h>
#include <string.h>

namespace {
struct Parser {
  const char* text; size_t length; size_t pos;
  void ws() { while (pos<length && (text[pos]==' '||text[pos]=='\t'||text[pos]=='\r'||text[pos]=='\n')) ++pos; }
  bool string(char* out,size_t cap,bool* truncated=nullptr) {
    if (truncated) *truncated=false;
    if (pos>=length || text[pos++]!='"') return false;
    size_t used=0;
    while (pos<length) {
      unsigned char c=static_cast<unsigned char>(text[pos++]);
      if (c=='"') {
        if (out && cap) {
          out[used<cap?used:cap-1]='\0';
          if (truncated ? (!*truncated && strlen(out)!=used) : strlen(out)!=used) return false;
        }
        return true;
      }
      if (c<0x20) return false;
      if (c=='\\') {
        if (pos>=length) return false;
        const char esc=text[pos++];
        switch (esc) {
          case '"': c='"'; break; case '\\': c='\\'; break; case '/': c='/'; break;
          case 'b': c='\b'; break; case 'f': c='\f'; break; case 'n': c='\n'; break;
          case 'r': c='\r'; break; case 't': c='\t'; break;
          case 'u': {
            if (length-pos<4) return false;
            unsigned code=0;
            for (unsigned j=0;j<4;j++) {
              const char h=text[pos++]; code<<=4;
              if (h>='0'&&h<='9') code+=h-'0';
              else if (h>='a'&&h<='f') code+=h-'a'+10;
              else if (h>='A'&&h<='F') code+=h-'A'+10;
              else return false;
            }
            c=code<=0x7f?static_cast<unsigned char>(code):'?';
            break;
          }
          default: return false;
        }
      }
      if (out) {
        if (!cap) return false;
        if (used+1>=cap) {
          if (!truncated) return false;
          *truncated=true;
        } else out[used]=static_cast<char>(c);
      }
      ++used;
    }
    return false;
  }
  bool compound(unsigned depth) {
    if (depth>6 || pos>=length) return false;
    const char open=text[pos++], close=open=='{'?'}':']';
    if (open!='{' && open!='[') return false;
    ws(); if (pos<length && text[pos]==close) { ++pos; return true; }
    for (;;) {
      if (open=='{') { if (!string(nullptr,0)) return false; ws(); if (pos>=length||text[pos++]!=':') return false; ws(); }
      if (!value(depth+1)) return false;
      ws(); if (pos>=length) return false;
      if (text[pos]==close) { ++pos; return true; }
      if (text[pos++]!=',') return false;
      ws();
    }
  }
  bool value(unsigned depth,char* scalar=nullptr,size_t cap=0,bool* isString=nullptr) {
    ws(); if (pos>=length) return false;
    if (isString) *isString=false;
    if (text[pos]=='"') {
      if (isString) *isString=true;
      return string(scalar,cap);
    }
    if (text[pos]=='{'||text[pos]=='[') return compound(depth);
    const size_t start=pos;
    while (pos<length && text[pos]!=',' && text[pos]!=']' && text[pos]!='}' && text[pos]!=' ' && text[pos]!='\t' && text[pos]!='\r' && text[pos]!='\n') ++pos;
    if (start==pos) return false;
    const size_t n=pos-start;
    bool valid=(n==4 && memcmp(text+start,"true",4)==0) || (n==5 && memcmp(text+start,"false",5)==0) || (n==4 && memcmp(text+start,"null",4)==0);
    if (!valid) {
      size_t j=start;
      if (text[j]=='-') ++j;
      if (j>=pos) return false;
      if (text[j]=='0') { ++j; if (j<pos&&text[j]>='0'&&text[j]<='9') return false; }
      else if (text[j]>='1'&&text[j]<='9') while (j<pos&&text[j]>='0'&&text[j]<='9') ++j;
      else return false;
      if (j<pos && text[j]=='.') { ++j; const size_t before=j; while (j<pos&&text[j]>='0'&&text[j]<='9') ++j; if (before==j) return false; }
      if (j<pos && (text[j]=='e'||text[j]=='E')) { ++j; if (j<pos&&(text[j]=='+'||text[j]=='-')) ++j; const size_t before=j; while(j<pos&&text[j]>='0'&&text[j]<='9') ++j; if(before==j) return false; }
      valid=j==pos;
    }
    if (!valid) return false;
    if (scalar) { if (n>=cap) return false; memcpy(scalar,text+start,n); scalar[n]='\0'; }
    return true;
  }
};
}

bool serialProtocolSafeId(const char* id) {
  if (!id || !*id) return false;
  for (const char* p=id;*p;p++) {
    const char c=*p;
    if (!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='-'||c=='_'||c=='.')) return false;
  }
  return true;
}

bool serialProtocolParse(const char* json,size_t length,SerialProtocolMessage& out) {
  memset(&out,0,sizeof(out)); out.version=-1;
  Parser p={json,length,0}; p.ws(); if (p.pos>=p.length||p.text[p.pos++]!='{') return false;
  bool haveId=false,haveType=false,haveVersion=false,haveState=false,haveAgent=false;
  bool haveRequestId=false,haveSessionId=false,haveDescription=false,haveOperation=false,haveProject=false;
  bool haveChoice=false,haveExpires=false,haveReviewOnly=false,haveCategory=false;
  bool haveFocusMode=false,haveActiveSessionCount=false,haveSelectedSessionPosition=false;
  p.ws(); if (p.pos<p.length&&p.text[p.pos]=='}') return false;
  for (;;) {
    char key[32]; if (!p.string(key,sizeof(key))) return false;
    p.ws(); if (p.pos>=p.length||p.text[p.pos++]!=':') return false; p.ws();
    if (!strcmp(key,"id") || !strcmp(key,"type") || !strcmp(key,"state") || !strcmp(key,"agent") ||
        !strcmp(key,"request_id") || !strcmp(key,"session_id") || !strcmp(key,"description") ||
        !strcmp(key,"operation") || !strcmp(key,"project") || !strcmp(key,"choice") ||
        !strcmp(key,"category") || !strcmp(key,"focus_mode")) {
      const bool isId=!strcmp(key,"id"), isType=!strcmp(key,"type"), isAgent=!strcmp(key,"agent");
      const bool isRequest=!strcmp(key,"request_id"), isSession=!strcmp(key,"session_id");
      const bool isDescription=!strcmp(key,"description"), isOperation=!strcmp(key,"operation");
      const bool isProject=!strcmp(key,"project"), isChoice=!strcmp(key,"choice");
      const bool isCategory=!strcmp(key,"category");
      const bool isFocusMode=!strcmp(key,"focus_mode");
      bool& present=isId?haveId:(isType?haveType:(isAgent?haveAgent:(!strcmp(key,"state")?haveState:
        (isRequest?haveRequestId:(isSession?haveSessionId:(isDescription?haveDescription:
        (isOperation?haveOperation:(isProject?haveProject:(isCategory?haveCategory:(isFocusMode?haveFocusMode:haveChoice))))))))));
      char* dest=isId?out.id:(isType?out.type:(isAgent?out.agent:(!strcmp(key,"state")?out.state:
        (isRequest?out.requestId:(isSession?out.sessionId:(isDescription?out.description:
        (isOperation?out.operation:(isProject?out.project:(isCategory?out.category:(isFocusMode?out.focusMode:out.choice))))))))));
      const size_t cap=isId?sizeof(out.id):(isType?sizeof(out.type):(isAgent?sizeof(out.agent):(!strcmp(key,"state")?sizeof(out.state):
        (isRequest?sizeof(out.requestId):(isSession?sizeof(out.sessionId):(isDescription?sizeof(out.description):
        (isOperation?sizeof(out.operation):(isProject?sizeof(out.project):(isCategory?sizeof(out.category):(isFocusMode?sizeof(out.focusMode):sizeof(out.choice)))))))))));
      bool truncated=false;
      if (present || !p.string(dest,cap,!isId&&!isType&&!isAgent&&!isRequest&&!isSession&&!isOperation&&!isProject&&!isChoice&&!isCategory&&!isFocusMode?&truncated:nullptr)) return false;
      present=true;
      if (isAgent) out.hasAgent=true;
      else if (isRequest) out.hasRequestId=true;
      else if (isSession) out.hasSessionId=true;
      else if (isDescription) { out.hasDescription=true; out.descriptionTruncated=truncated; }
      else if (isOperation) out.hasOperation=true;
      else if (isProject) out.hasProject=true;
      else if (isCategory) out.hasCategory=true;
      else if (isFocusMode) out.hasFocusMode=true;
      else if (isChoice) out.hasChoice=true;
      else if (!isId && !isType) out.hasState=true;
    } else if (!strcmp(key,"expires_in_s")) {
      char number[16]; bool isString=false;
      if (haveExpires || !p.value(0,number,sizeof(number),&isString) || isString) return false;
      char* end=nullptr; const long value=strtol(number,&end,10);
      if (end==number || *end!='\0' || value<1 || value>300) return false;
      out.expiresInSeconds=static_cast<uint16_t>(value); out.hasExpires=true; haveExpires=true;
    } else if (!strcmp(key,"active_session_count") || !strcmp(key,"selected_session_position")) {
      const bool count=!strcmp(key,"active_session_count");
      bool& present=count?haveActiveSessionCount:haveSelectedSessionPosition;
      char number[8]; bool isString=false;
      if (present || !p.value(0,number,sizeof(number),&isString) || isString) return false;
      char* end=nullptr; const long value=strtol(number,&end,10);
      if (end==number || *end!='\0' || value<0 || value>99) return false;
      if (count) { out.activeSessionCount=static_cast<uint8_t>(value); out.hasActiveSessionCount=true; }
      else { out.selectedSessionPosition=static_cast<uint8_t>(value); out.hasSelectedSessionPosition=true; }
      present=true;
    } else if (!strcmp(key,"review_only")) {
      char boolean[8]; bool isString=false;
      if (haveReviewOnly || !p.value(0,boolean,sizeof(boolean),&isString) || isString ||
          (strcmp(boolean,"true") && strcmp(boolean,"false"))) return false;
      out.hasReviewOnly=true; out.reviewOnly=strcmp(boolean,"true")==0; haveReviewOnly=true;
    } else if (!strcmp(key,"v")) {
      char number[16]; bool isString=false;
      if (haveVersion || !p.value(0,number,sizeof(number),&isString) || isString) return false;
      char* end=nullptr; const long v=strtol(number,&end,10);
      if (end==number || *end!='\0' || v<0 || v>32767) return false;
      out.version=static_cast<int>(v); haveVersion=true;
    } else if (!p.value(0)) return false;
    p.ws(); if (p.pos>=p.length) return false;
    if (p.text[p.pos]=='}') { ++p.pos; break; }
    if (p.text[p.pos++]!=',') return false;
    p.ws();
  }
  p.ws();
  return p.pos==p.length && haveId && haveType && haveVersion && serialProtocolSafeId(out.id);
}
