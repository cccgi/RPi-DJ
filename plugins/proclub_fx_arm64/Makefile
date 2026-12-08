CXX ?= g++
CXXFLAGS ?= -O3 -std=c++17 -fPIC -fvisibility=hidden -Wall -Wextra -fno-exceptions
LDFLAGS ?= -shared -lm

BUNDLE_DIR = build/proclub_fx.lv2
TARGET = $(BUNDLE_DIR)/proclub_fx.so
LV2_INSTALL_DIR ?= /usr/local/lib/lv2/proclub_fx.lv2

all: $(TARGET)

$(TARGET): src/proclub_fx.cpp lv2/manifest.ttl lv2/proclub_fx.ttl lv2/LICENSE.txt
	mkdir -p $(BUNDLE_DIR)
	$(CXX) $(CXXFLAGS) src/proclub_fx.cpp -o $(TARGET) $(LDFLAGS)
	cp lv2/manifest.ttl lv2/proclub_fx.ttl lv2/LICENSE.txt $(BUNDLE_DIR)/

install: $(TARGET)
	install -d $(LV2_INSTALL_DIR)
	install -m 755 $(TARGET) $(LV2_INSTALL_DIR)/proclub_fx.so
	install -m 644 lv2/manifest.ttl lv2/proclub_fx.ttl lv2/LICENSE.txt $(LV2_INSTALL_DIR)/

clean:
	rm -rf build

.PHONY: all install clean
