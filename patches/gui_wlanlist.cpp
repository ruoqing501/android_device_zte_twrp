/*
 * Skyward-style WLAN list widget for NX819J TWRP theme.
 * Rows are rendered like the Skyward recovery WLAN page: signal fan, SSID,
 * optional band tag and "已保存" subtitle, padlock and round details button.
 */

#include <string.h>
#include <pthread.h>
#include <algorithm>

extern "C" {
#include "../twcommon.h"
}
#include "minuitwrp/minui.h"
#include "minuitwrp/truetype.hpp"

#include "rapidxml.hpp"
#include "objects.hpp"
#include "../data.hpp"
#include "pages.hpp"
#include "gui.h"

// Global WLAN list
static std::vector<GUIWlanList::WlanItem> gWlanList;
static pthread_mutex_t gWlanListMutex = PTHREAD_MUTEX_INITIALIZER;

void SetWlanList(const std::vector<GUIWlanList::WlanItem>& list) {
	pthread_mutex_lock(&gWlanListMutex);
	gWlanList = list;
	pthread_mutex_unlock(&gWlanListMutex);
}

std::vector<GUIWlanList::WlanItem> GetWlanList() {
	pthread_mutex_lock(&gWlanListMutex);
	std::vector<GUIWlanList::WlanItem> list = gWlanList;
	pthread_mutex_unlock(&gWlanListMutex);
	return list;
}

static std::string wlan_encryption_label(const std::string& enc) {
	if (enc.empty() || enc == "Open")
		return "无";
	if (enc == "WEP")
		return "WEP";
	if (enc == "WPA3")
		return "WPA3-Personal";
	if (enc == "WPA2")
		return "WPA/WPA2-Personal";
	if (enc == "WPA")
		return "WPA/WPA2-Personal";
	if (enc == "OWE")
		return "增强开放";
	return enc;
}

GUIWlanList::GUIWlanList(xml_node<>* node) : GUIScrollList(node)
{
	xml_attribute<>* attr;
	xml_node<>* child;

	mIconSelected = mIconUnselected = NULL;
	mUpdate = 0;
	updateList = false;
	mConditionActive = isConditionTrue();
	mDetailsPressed = NO_ITEM;
	mRowHeight = 125;
	mSubtitleFont = NULL;
	mSubtitleColor = mFontColor;
	mAccentColor = mFontColor;
	for (int i = 0; i < 4; i++)
		mFan[i] = NULL;
	for (int i = 0; i < 8; i++)
		mTag[i] = NULL;
	mLock = NULL;
	mRound = NULL;

	child = FindNode(node, "wlanrow");
	if (child) {
		mRowHeight = scale_theme_y(LoadAttrInt(child, "rowheight", 125));
		FontResource* sub = LoadAttrFont(child, "subtitlefont");
		if (sub)
			mSubtitleFont = sub;
		mSubtitleColor = LoadAttrColor(child, "subtitlecolor", mFontColor);
		mAccentColor = LoadAttrColor(child, "accentcolor", mFontColor);
	}
	if (mRowHeight > 0) {
		actualItemHeight = mRowHeight;
		touchDebounce = std::max(6, actualItemHeight / 3);
	}
	if (!mSubtitleFont)
		mSubtitleFont = mFont;

	const ResourceManager* res = PageManager::GetResources();
	if (res) {
		for (int i = 0; i < 4; i++) {
			char name[64];
			snprintf(name, sizeof(name), "skyward_wlan_fan_%d", i);
			mFan[i] = res->FindImage(name);
		}
		mLock = res->FindImage("skyward_wlan_lock");
		mRound = res->FindImage("skyward_wlan_round");
		mTag[2] = res->FindImage("skyward_wlan_tag_5g");
		mTag[3] = res->FindImage("skyward_wlan_tag_24_5");
		mTag[4] = res->FindImage("skyward_wlan_tag_6g");
		mTag[5] = res->FindImage("skyward_wlan_tag_24_6");
		mTag[6] = res->FindImage("skyward_wlan_tag_5_6");
		mTag[7] = res->FindImage("skyward_wlan_tag_24_5_6");
	}

	// Handle the result variable
	child = FindNode(node, "data");
	if (child) {
		attr = child->first_attribute("name");
		if (attr)
			mVariable = attr->value();
	}
	if (!mVariable.empty())
		DataManager::GetValue(mVariable, currentValue);

	// Row / details actions declared inside <wlanlist>
	for (xml_node<>* act = node->first_node("action"); act; act = act->next_sibling("action")) {
		std::string role = "select";
		xml_attribute<>* role_attr = act->first_attribute("role");
		if (role_attr)
			role = role_attr->value();
		GUIAction* gui_action = new GUIAction(act);
		if (role == "details")
			mDetailsActions.push_back(gui_action);
		else
			mSelectActions.push_back(gui_action);
	}

	updateList = true;
}

GUIWlanList::~GUIWlanList()
{
	for (size_t i = 0; i < mSelectActions.size(); i++)
		delete mSelectActions[i];
	for (size_t i = 0; i < mDetailsActions.size(); i++)
		delete mDetailsActions[i];
}

void GUIWlanList::SelectItem(size_t index)
{
	if (index >= mList.size())
		return;
	const WlanItem& it = mList[index];
	DataManager::SetValue("tw_selected_wlan", it.ssid);
	DataManager::SetValue("tw_selected_wlan_encryption", it.encryption);
	DataManager::SetValue("tw_selected_wlan_encryption_text", wlan_encryption_label(it.encryption));
	DataManager::SetValue("tw_selected_wlan_kind", std::to_string(it.kind));
	DataManager::SetValue("tw_selected_wlan_level", std::to_string(it.level));
	DataManager::SetValue("tw_selected_wlan_signal", std::to_string(it.signal_dbm));
	DataManager::SetValue("tw_selected_wlan_band", std::to_string(it.band_flags));
	DataManager::SetValue("tw_selected_wlan_saved", it.saved ? "1" : "0");
	DataManager::SetValue("tw_selected_wlan_freq", std::to_string(it.freq_mhz));
}

void GUIWlanList::RunItemActions(const std::vector<GUIAction*>& actions)
{
	for (size_t i = 0; i < actions.size(); i++) {
		if (actions[i])
			actions[i]->NotifyVarChange("", "");
	}
}

void GUIWlanList::NotifySelect(size_t item_selected)
{
	if (item_selected >= mList.size())
		return;
	const WlanItem& it = mList[item_selected];
	if (it.kind == 3)
		return;
	for (size_t i = 0; i < mList.size(); i++)
		mList[i].selected = false;
	mList[item_selected].selected = true;
	SelectItem(item_selected);
	mUpdate = 1;
	RunItemActions(mSelectActions);
}

int GUIWlanList::NotifyTouch(TOUCH_STATE state, int x, int y)
{
	if (!isConditionTrue())
		return -1;

	if (state == TOUCH_START) {
		mDetailsPressed = NO_ITEM;
		size_t idx = HitTestItem(x, y);
		if (idx != NO_ITEM && idx < mList.size() &&
		    (mList[idx].kind == 0 || mList[idx].kind == 2) &&
		    x >= mRenderX + mRenderW - scale_theme_x(136)) {
			mDetailsPressed = idx;
			return 0;
		}
		return GUIScrollList::NotifyTouch(state, x, y);
	}

	if (mDetailsPressed != NO_ITEM) {
		if (state == TOUCH_RELEASE) {
			size_t idx = mDetailsPressed;
			mDetailsPressed = NO_ITEM;
			if (idx < mList.size() && HitTestItem(x, y) == idx) {
				for (size_t i = 0; i < mList.size(); i++)
					mList[i].selected = false;
				mList[idx].selected = true;
				SelectItem(idx);
				mUpdate = 1;
				RunItemActions(mDetailsActions);
			}
		} else {
			mDetailsPressed = NO_ITEM;
		}
		return 0;
	}

	return GUIScrollList::NotifyTouch(state, x, y);
}

int GUIWlanList::Update(void)
{
	if (!isConditionTrue()) {
		mConditionActive = false;
		return 0;
	}

	if (!mConditionActive) {
		// Condition turned true without a NotifyVarChange we acted on
		// (e.g. results were filled while tw_wlan_enabled was still 0).
		mConditionActive = true;
		mList = GetWlanList();
		updateList = false;
		firstDisplayedItem = 0;
		y_offset = 0;
		scrollingSpeed = 0;
		mUpdate = 1;
	}

	if (updateList) {
		mList = GetWlanList();
		updateList = false;
		mUpdate = 1;
	}

	int ret = GUIScrollList::Update();

	if (mUpdate) {
		mUpdate = 0;
		Render();
		return 2;
	}

	return ret;
}

int GUIWlanList::NotifyVarChange(const std::string& varName, const std::string& value)
{
	GUIScrollList::NotifyVarChange(varName, value);

	if (!isConditionTrue()) {
		mConditionActive = false;
		return 0;
	}

	bool became_active = !mConditionActive;
	mConditionActive = true;
	if (varName == "tw_wlan_list_update" || became_active) {
		mList = GetWlanList();
		updateList = false;
		firstDisplayedItem = 0;
		y_offset = 0;
		scrollingSpeed = 0;
		mUpdate = 1;
		return 0;
	}

	return 0;
}

void GUIWlanList::SetPageFocus(int inFocus)
{
	GUIScrollList::SetPageFocus(inFocus);
	if (inFocus) {
		mList = GetWlanList();
		updateList = false;
		mUpdate = 1;
	}
}

size_t GUIWlanList::GetItemCount()
{
	return mList.size();
}

void GUIWlanList::RenderItem(size_t itemindex, int yPos, bool selected)
{
	if (itemindex >= mList.size())
		return;

	const WlanItem& it = mList[itemindex];
	const int rx = mRenderX;
	const int rw = mRenderW;
	const int sInner = scale_theme_x(48);
	const int innerX = rx + sInner;
	const int cy = yPos + actualItemHeight / 2;

	if (selected && it.kind != 3) {
		gr_color(mHighlightColor.red, mHighlightColor.green, mHighlightColor.blue, mHighlightColor.alpha);
		gr_fill(rx + 12, yPos + 6, rw - 24, actualItemHeight - 12);
	}

	if (it.kind == 3) {
		// Section label inside the list (e.g. 已保存的网络)
		if (mSubtitleFont && mSubtitleFont->GetResource()) {
			gr_color(mSubtitleColor.red, mSubtitleColor.green, mSubtitleColor.blue, mSubtitleColor.alpha);
			gr_textEx_scaleW(innerX, cy, it.ssid.c_str(), mSubtitleFont->GetResource(),
					 rw - 96, TEXT_ONLY_RIGHT, 0);
		}
		return;
	}

	if (!mFont || !mFont->GetResource())
		return;

	// Signal fan
	if (it.kind != 1) {
		int level = std::max(0, std::min(3, it.level));
		ImageResource* fan = mFan[level];
		if (!fan || !fan->GetResource())
			fan = mFan[0];
		if (fan && fan->GetResource()) {
			int fw = fan->GetWidth();
			int fh = fan->GetHeight();
			gr_blit(fan->GetResource(), 0, 0, fw, fh,
				rx + scale_theme_x(82) - fw / 2, cy - fh / 2);
		}
	}

	int textX = rx + ((it.kind == 1) ? sInner : scale_theme_x(164));
	int roundW = (mRound && mRound->GetResource()) ? mRound->GetWidth() : scale_theme_x(64);
	int roundH = (mRound && mRound->GetResource()) ? mRound->GetHeight() : scale_theme_y(64);
	int roundRight = rx + rw - sInner;
	int roundLeft = roundRight - roundW;
	bool hasTrail = (it.kind == 0 || it.kind == 2);
	int trailLeft = roundLeft;
	int lockW = 0;
	int lockGap = scale_theme_x(48);
	if (hasTrail && it.locked && mLock && mLock->GetResource())
		lockW = mLock->GetWidth();
	if (hasTrail && lockW > 0)
		trailLeft = roundLeft - lockGap - lockW;
	int maxTitleRight = trailLeft - scale_theme_x(24);

	bool colorSet = false;
	if (it.kind == 1) {
		gr_color(mAccentColor.red, mAccentColor.green, mAccentColor.blue, mAccentColor.alpha);
	} else if (selected) {
		gr_color(mFontHighlightColor.red, mFontHighlightColor.green, mFontHighlightColor.blue, mFontHighlightColor.alpha);
	} else {
		gr_color(mFontColor.red, mFontColor.green, mFontColor.blue, mFontColor.alpha);
	}
	colorSet = true;
	(void)colorSet;

	int avail = std::max(0, maxTitleRight - textX);
	ImageResource* tag = NULL;
	if (it.kind == 0 && it.band_flags >= 0 && it.band_flags < 8)
		tag = mTag[it.band_flags];
	int tagW = 0, tagH = 0;
	if (tag && tag->GetResource()) {
		tagW = tag->GetWidth();
		tagH = tag->GetHeight();
	}
	int tagGap = scale_theme_x(15);
	int titleMax = avail;
	if (tagW > 0 && avail > tagW + tagGap + 110)
		titleMax = avail - tagW - tagGap;

	bool hasSub = !it.subtitle.empty() && mSubtitleFont && mSubtitleFont->GetResource();
	int titleCy = hasSub ? yPos + actualItemHeight * 38 / 100 : cy;
	int subCy = hasSub ? yPos + actualItemHeight * 72 / 100 : cy;

	int measured = twrpTruetype::gr_ttf_measureEx(it.ssid.c_str(), mFont->GetResource());
	gr_textEx_scaleW(textX, titleCy, it.ssid.c_str(), mFont->GetResource(),
			 std::max(0, titleMax), TEXT_ONLY_RIGHT, 0);

	if (tag && tag->GetResource() && tagW > 0) {
		int titleW = std::min(measured, std::max(0, titleMax));
		int tagX = textX + titleW + tagGap;
		if (tagX + tagW <= maxTitleRight)
			gr_blit(tag->GetResource(), 0, 0, tagW, tagH, tagX, titleCy - tagH / 2);
	}

	if (hasSub) {
		gr_color(mSubtitleColor.red, mSubtitleColor.green, mSubtitleColor.blue, mSubtitleColor.alpha);
		gr_textEx_scaleW(textX, subCy, it.subtitle.c_str(), mSubtitleFont->GetResource(),
				 std::max(0, maxTitleRight - textX), TEXT_ONLY_RIGHT, 0);
	}

	if (hasTrail) {
		if (mRound && mRound->GetResource())
			gr_blit(mRound->GetResource(), 0, 0, roundW, roundH,
				roundLeft, cy - roundH / 2);
		if (it.locked && mLock && mLock->GetResource()) {
			int lw = mLock->GetWidth();
			int lh = mLock->GetHeight();
			gr_blit(mLock->GetResource(), 0, 0, lw, lh,
				roundLeft - lockGap - lw, cy - lh / 2);
		}
	}
}
