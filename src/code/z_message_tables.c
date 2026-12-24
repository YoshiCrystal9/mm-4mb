#include "global.h"
#include "message_data_static.h"

#define DEFINE_MESSAGE(textId, type, yPos, msg) { textId, (((type) & 0xF) << 4) | ((yPos) & 0xF), _message_##textId },

MessageTableEntry sMessageTableNES[] = {
#include "assets/text/message_data.h"
    { 0xFFFF, 0, NULL },
};

#undef DEFINE_MESSAGE

#define DEFINE_MESSAGE(textId, type, yPos, msg) \
    { textId, (((type) & 0xF) << 4) | ((yPos) & 0xF), _message_##textId##_staff },

MessageTableEntry sMessageTableCredits[] = {
#include "assets/text/message_data_staff.h"
    { 0xFFFF, 0, NULL },
};

#undef DEFINE_MESSAGE
