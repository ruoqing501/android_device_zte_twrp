// ===== NX819J USB OTG storage scanner v1 =====
// Discover USB mass-storage disks behind the xHCI host controller and expose
// their partitions as storage entries. Runs whenever a storage/mount list is
// built, so a drive plugged in before or after recovery started is picked up.
static bool usb_otg_mount_point(const std::string& mp) {
	return mp == "/usb-otg" || mp.compare(0, 9, "/usb-otg-") == 0;
}

void TWPartitionManager::Refresh_USB_Storage() {
	std::vector<std::string> devs;
	DIR* block = opendir("/sys/block");
	if (block == NULL)
		return;
	struct dirent* de;
	while ((de = readdir(block)) != NULL) {
		std::string disk = de->d_name;
		if (disk.size() < 3 || disk.compare(0, 2, "sd") != 0)
			continue;
		std::string sys = "/sys/block/" + disk;
		char resolved[PATH_MAX];
		if (!realpath(sys.c_str(), resolved))
			continue;
		std::string rpath(resolved);
		if (rpath.find("xhci-hcd") == std::string::npos && rpath.find("/usb") == std::string::npos)
			continue;
		std::vector<std::string> parts;
		DIR* pdir = opendir(sys.c_str());
		if (pdir != NULL) {
			struct dirent* pe;
			while ((pe = readdir(pdir)) != NULL) {
				std::string pname = pe->d_name;
				if (pname.size() <= disk.size() || pname.compare(0, disk.size(), disk) != 0)
					continue;
				std::string pdev = "/dev/block/" + pname;
				struct stat st;
				if (stat(pdev.c_str(), &st) == 0 && S_ISBLK(st.st_mode))
					parts.push_back(pdev);
			}
			closedir(pdir);
		}
		if (parts.empty()) {
			std::string wdev = "/dev/block/" + disk;
			struct stat st;
			if (stat(wdev.c_str(), &st) == 0 && S_ISBLK(st.st_mode))
				parts.push_back(wdev);
		}
		std::sort(parts.begin(), parts.end());
		for (size_t i = 0; i < parts.size(); i++)
			devs.push_back(parts[i]);
	}
	closedir(block);

	for (std::vector<TWPartition*>::iterator it = Partitions.begin(); it != Partitions.end(); ) {
		TWPartition* part = *it;
		if (!usb_otg_mount_point(part->Mount_Point)) {
			++it;
			continue;
		}
		bool present = false;
		for (size_t i = 0; i < devs.size(); i++) {
			if (part->Original_Path == devs[i] || part->Primary_Block_Device == devs[i] ||
			    part->Actual_Block_Device == devs[i]) {
				present = true;
				break;
			}
		}
		if (!present) {
			LOGINFO("USB OTG storage removed: '%s' (%s)\n", part->Mount_Point.c_str(),
				part->Original_Path.c_str());
			if (part->Is_Mounted())
				part->UnMount(false);
			rmdir(part->Mount_Point.c_str());
			it = Partitions.erase(it);
			delete part;
		} else {
			++it;
		}
	}

	for (size_t i = 0; i < devs.size(); i++) {
		bool exists = false;
		for (std::vector<TWPartition*>::iterator it = Partitions.begin(); it != Partitions.end(); ++it) {
			if (usb_otg_mount_point((*it)->Mount_Point) &&
			    ((*it)->Original_Path == devs[i] || (*it)->Primary_Block_Device == devs[i] ||
			     (*it)->Actual_Block_Device == devs[i])) {
				exists = true;
				break;
			}
		}
		if (exists)
			continue;
		std::string mp = "/usb-otg";
		int suffix = 2;
		while (Find_Partition_By_Path(mp) != NULL)
			mp = "/usb-otg-" + TWFunc::to_string(suffix++);
		std::string line = devs[i] + " " + mp + " auto nosuid,nodev,utf8 defaults";
		TWPartition* part = new TWPartition();
		if (!part->Process_Fstab_Line(line.c_str(), false, NULL)) {
			delete part;
			continue;
		}
		part->Removable = true;
		part->Is_Storage = true;
		part->Can_Be_Mounted = true;
		part->Can_Be_Wiped = true;
		part->Wipe_Available_in_GUI = true;
		part->Find_Actual_Block_Device();
		if (!part->Is_Present) {
			delete part;
			continue;
		}
		int idx = 1;
		for (std::vector<TWPartition*>::iterator it = Partitions.begin(); it != Partitions.end(); ++it) {
			if (usb_otg_mount_point((*it)->Mount_Point))
				idx++;
		}
		std::string name = idx <= 1 ? std::string("USB OTG") : ("USB OTG " + TWFunc::to_string(idx));
		part->Display_Name = name;
		part->Backup_Display_Name = name;
		part->Storage_Name = name;
		part->Update_Size(false);
		Output_Partition(part);
		Add_Partition(part);
		LOGINFO("USB OTG storage added: %s -> %s (%s)\n", part->Mount_Point.c_str(),
			part->Actual_Block_Device.c_str(), part->Current_File_System.c_str());
	}
}
// ===== end NX819J USB OTG storage scanner =====
