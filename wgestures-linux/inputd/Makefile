# WGestures for Linux — C11 inputd Makefile (Track A)

CC ?= gcc
CFLAGS ?= -O2
WERROR ?= 0
WARN_FLAGS := -std=c11 -Wall -Wextra -Wpedantic -Wshadow -Wformat=2
ifeq ($(WERROR),1)
WARN_FLAGS += -Werror
endif
DEFS := -D_GNU_SOURCE
ALL_CFLAGS := $(WARN_FLAGS) $(DEFS) $(CFLAGS) -Isrc

PREFIX ?= /usr/local
LIBEXECDIR ?= $(PREFIX)/libexec
SYSTEMD_UNIT_DIR ?= /etc/systemd/system
UDEV_RULES_DIR ?= /etc/udev/rules.d

BUILD_DIR := build
BIN := $(BUILD_DIR)/wgestures-inputd
TEST_BIN := $(BUILD_DIR)/test_state_machine

CORE_SRCS := \
	src/protocol.c \
	src/state_machine.c \
	src/uinput_dev.c \
	src/evdev_mgr.c \
	src/ipc_server.c

DAEMON_SRCS := src/main.c $(CORE_SRCS)
DAEMON_OBJS := $(patsubst src/%.c,$(BUILD_DIR)/%.o,$(DAEMON_SRCS))

TEST_SRCS := \
	tests/test_state_machine.c \
	src/protocol.c \
	src/state_machine.c \
	src/ipc_server.c \
	src/uinput_dev.c \
	src/evdev_mgr.c

.PHONY: all test install uninstall clean

all: $(BIN)

$(BUILD_DIR):
	@mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/%.o: src/%.c | $(BUILD_DIR)
	$(CC) $(ALL_CFLAGS) -c $< -o $@

$(BIN): $(DAEMON_OBJS)
	$(CC) $(ALL_CFLAGS) $(LDFLAGS) $^ -o $@

$(TEST_BIN): $(TEST_SRCS) | $(BUILD_DIR)
	$(CC) $(ALL_CFLAGS) $(LDFLAGS) $(TEST_SRCS) -o $@

test: $(TEST_BIN)
	./$(TEST_BIN)

install: $(BIN)
	install -d -m 0755 "$(DESTDIR)$(LIBEXECDIR)"
	install -m 0755 "$(BIN)" "$(DESTDIR)$(LIBEXECDIR)/wgestures-inputd"
	install -d -m 0755 "$(DESTDIR)$(UDEV_RULES_DIR)"
	install -m 0644 99-wgestures-inputd.rules "$(DESTDIR)$(UDEV_RULES_DIR)/99-wgestures-inputd.rules"
	install -d -m 0755 "$(DESTDIR)$(SYSTEMD_UNIT_DIR)"
	sed "s|/usr/local/libexec/wgestures-inputd|$(LIBEXECDIR)/wgestures-inputd|g" \
		wgestures-inputd.service > "$(BUILD_DIR)/wgestures-inputd.service.rendered"
	install -m 0644 "$(BUILD_DIR)/wgestures-inputd.service.rendered" \
		"$(DESTDIR)$(SYSTEMD_UNIT_DIR)/wgestures-inputd.service"

uninstall:
	rm -f "$(DESTDIR)$(LIBEXECDIR)/wgestures-inputd"
	rm -f "$(DESTDIR)$(UDEV_RULES_DIR)/99-wgestures-inputd.rules"
	rm -f "$(DESTDIR)$(SYSTEMD_UNIT_DIR)/wgestures-inputd.service"

clean:
	rm -rf $(BUILD_DIR)
